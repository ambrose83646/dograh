"""End-to-end check: the service runs on more than one web process.

The service runs with two web processes behind the proxy, as
``FASTAPI_WORKERS=2`` gives. A clinic signs up. Its assistant places one real
call to a phone menu that takes keys only (the approved test number plays the
menu). During the call, and after it, the test speaks to each web process
directly, so that one of them is always the process that does not run the call.

Ways more than one process can fail, and the step that shows it:

1. A new account is set up two times, because its first two requests came to
   two processes at the same moment.                              (step 1)
2. During a call, the process that does not run it shows 0 seconds and no
   words, so an assistant thinks that the call is stuck.          (step 2)
3. After a key press Twilio opens the media socket again. The proxy gives it
   to the process that does not run the call: the call goes silent and the
   agent never hears the desk behind the menu.                    (step 2)
4. The entry that names the process of a call stays after the call.
                                                                  (step 2)
5. Two payments for minute packs arrive at two processes at the same moment.
   Each process reads the account, adds its pack, and writes: one pack is
   lost.                                                          (step 3)
6. One payment is reported two times, to two processes at the same moment,
   and adds two packs.                                            (step 3)
7. A request with the address of process 1 comes to process 0 and is used
   there.                                                         (step 4)
8. A person from the internet reads the progress of a call from the address
   that the processes use between themselves.                     (step 4)

``conference.py`` shows the same for the call that brings the user in: run it
with ``VERIFY_BASE_URL`` set to the proxy. The log of each process then shows
the requests of Twilio that came with ``/w/<index>``.

Only the approved test number is dialled. Run it with the same environment as
verify.py, plus ``REDIS_URL``.
"""

import argparse
import asyncio
import os
import random
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import redis.asyncio as aioredis

sys.path.insert(0, str(Path(__file__).parent))
from verify import (  # noqa: E402
    Assistant,
    Report,
    TestPhone,
    ToolRefused,
    sign_up,
    transcript_turns,
    write_report,
)


async def run(args, report: Report) -> None:
    run_id = datetime.now(UTC).strftime("%m%d%H%M%S")
    operator = {"X-Operator-Token": args.operator_token}
    workers = [w.rstrip("/") for w in args.workers.split(",")]
    report.evidence.update(
        run_id=run_id, base_url=args.base_url, workers=workers,
        started_at=datetime.now(UTC).isoformat(),
    )  # fmt: skip
    phone = TestPhone(args.test_phone, args.twilio_account_sid, args.twilio_auth_token)
    store = aioredis.from_url(args.redis_url, decode_responses=True)
    clinic = None

    async with httpx.AsyncClient(base_url=args.base_url, timeout=60) as http:
        try:
            # --- Step 1: a new account, first used on both processes at once --
            clinic = await sign_up(http, "Lakeside Family Care", run_id, operator)
            org = clinic["organization_id"]
            on_worker = [Assistant(w + "/mcp/", clinic["api_key"]) for w in workers]
            via_proxy = Assistant(
                args.base_url.rstrip("/") + "/mcp/", clinic["api_key"]
            )
            first = await asyncio.gather(
                *(ai.call("get_account_status") for ai in on_worker * 2),
                return_exceptions=True,
            )
            # A request that comes while the setup runs is told to try again.
            ready = None
            for _ in range(12):
                ready = await via_proxy.refusal("get_account_status")
                if ready is None:
                    break
                await asyncio.sleep(5)
            subaccounts = await phone.subaccounts(org)
            answers = [
                "try again" if isinstance(r, ToolRefused) else
                type(r).__name__ if isinstance(r, Exception) else "ok"
                for r in first
            ]  # fmt: skip
            report.check(
                "Step 1: four first requests of a new account, two to each "
                "process at the same moment, set the account up one time",
                len(subaccounts) == 1
                and ready is None
                and "ok" in answers
                and set(answers) <= {"ok", "try again"},
                f"{len(subaccounts)} Twilio subaccount(s); answers: {answers}",
            )
            (
                await http.post(
                    f"/api/v1/platform/operator/accounts/{org}/assign-number",
                    headers=operator,
                )
            ).raise_for_status()

            # --- Step 2: a call through a key menu, seen from both processes --
            departments = ["the pharmacy", "billing", "appointments", "medical records"]
            random.shuffle(departments)
            if departments[0] == "appointments":
                departments[0], departments[2] = departments[2], departments[0]
            option = str(departments.index("appointments") + 1)
            double = str(random.randint(1, 9))
            member = f"{random.randint(1, 9)}{double}{double}{random.randint(10, 99)}"
            slot_day, slot_hour = random.choice(
                [("Tuesday", "ten"), ("Wednesday", "eleven"), ("Friday", "two")]
            )
            await phone.answer_with_menu(
                [
                    (
                        "Thank you for calling Lakeside Medical Group. Please listen "
                        "to all options. "
                        + " ".join(
                            f"For {d}, press {i}."
                            for i, d in enumerate(departments, start=1)
                        ),
                        option,
                        [str(i) for i in range(1, 5) if str(i) != option],
                    ),
                    ("Please enter the patient's five digit member number.", member, []),
                ],
                after=(
                    '<Say>Thank you. One moment please.</Say><Pause length="3"/>'
                    '<Say voice="man">Appointments desk, this is Robin. How can I '
                    'help you?</Say><Pause length="12"/>'
                    f'<Say voice="man">Okay. The next opening for a check-up is '
                    f"{slot_day} at {slot_hour} o'clock. I have put the patient "
                    'down for that time. Goodbye.</Say><Pause length="15"/>'
                ),
            )  # fmt: skip
            call_started = time.time()
            placed = await via_proxy.call(
                "place_call",
                phone_number=phone.number,
                task=(
                    "Call Lakeside Medical Group and ask the appointments desk for "
                    "the next opening for a check-up for the patient Sam Carter. "
                    "Bring back the day and the time."
                ),
                background=f"Sam Carter's member number is {member}.",
                on_behalf_of="Sam Carter",
                call_reason="to book a check-up",
            )
            call_id = placed["call_id"]
            # Each sample: what each process says about the call at one moment.
            samples: list[dict] = []
            owners: set[int] = set()
            result: dict = {}
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                await asyncio.sleep(4)
                entries = [
                    int(await store.get(k))
                    async for k in store.scan_iter("platform:live_call:*")
                ]
                answers = await asyncio.gather(
                    *(ai.call("get_call_result", call_id=call_id) for ai in on_worker)
                )
                owners.update(entries)
                samples.append(
                    {
                        "at": round(time.time() - call_started),
                        "process_of_call": entries,
                        "answers": [
                            {
                                "status": a["status"],
                                "seconds": a.get("duration_seconds"),
                                "words": len(str(a.get("transcript") or "").split()),
                            }
                            for a in answers
                        ],
                    }
                )
                print(f"    {samples[-1]}")
                result = answers[0]
                if all(
                    a["status"] in ("completed", "failed")
                    and (a.get("transcript") or a["status"] == "failed")
                    for a in answers
                ):
                    break
            for _ in range(4):
                if (result.get("result") or {}).get("outcome_summary"):
                    break
                await asyncio.sleep(10)
                result = await via_proxy.call("get_call_result", call_id=call_id)
            left_over = [k async for k in store.scan_iter("platform:live_call:*")]
            heard_keys = await phone.keys_heard(call_started)
            report.evidence.update(
                call=result, samples=samples, menu_keys_heard_by_twilio=heard_keys,
                process_of_call=sorted(owners),
            )  # fmt: skip
            live = [
                s for s in samples
                if s["process_of_call"]
                and all(a["status"] == "in_progress" for a in s["answers"])
            ]  # fmt: skip
            other = [
                s["answers"][1 - s["process_of_call"][0]]
                for s in live
                if len(workers) == 2
            ]
            report.check(
                "Step 2: during the call, the process that does not run it "
                "shows the seconds and the words so far, the same as the "
                "process that runs it",
                len(owners) == 1
                and len(other) >= 3
                and other[-1]["seconds"] > other[0]["seconds"] > 0
                and other[-1]["words"] > 20
                and all(
                    abs(s["answers"][0]["seconds"] - s["answers"][1]["seconds"]) <= 2
                    and abs(s["answers"][0]["words"] - s["answers"][1]["words"]) <= 15
                    for s in live
                ),
                f"the call ran on process {sorted(owners)}; {len(live)} samples "
                f"during the call; the other process showed "
                f"{[(a['seconds'], a['words']) for a in other]} (seconds, words)",
            )
            summary = str((result.get("result") or {}).get("outcome_summary") or "")
            heard = " ".join(
                t for r, t in transcript_turns(result.get("transcript", "")) if r == "user"
            ).lower()  # fmt: skip
            pressed = [str(k).rstrip("#") for k in result.get("keys_pressed") or []]
            report.check(
                "Step 2: after each of the two key entries the call continues "
                "on its process: the agent hears the desk behind the menu and "
                "brings back the answer",
                result.get("status") == "completed"
                and len(heard_keys) == 2
                and pressed == [option, member]
                and slot_day.lower() in summary.lower()
                and "robin" in heard,
                f"keys {result.get('keys_pressed')} (right: {[option, member]}); "
                f"key entries Twilio heard: {len(heard_keys)}; right answer "
                f"{slot_day} at {slot_hour}; summary: {summary!r}",
            )
            report.check(
                "Step 2: after the call no entry for it stays in the shared store",
                not left_over,
                f"entries: {left_over}",
            )

            # --- Step 3: payments that arrive at both processes at once -------
            now = datetime.now(UTC)
            plan = await http.put(
                f"/api/v1/platform/operator/accounts/{org}/plan",
                headers=operator,
                json={
                    "name": "Monthly", "included_seconds": 6000,
                    "period_start": (now - timedelta(days=1)).isoformat(),
                    "period_end": (now + timedelta(days=30)).isoformat(),
                    "pack_limit": 50,
                },
            )  # fmt: skip
            plan.raise_for_status()
            pack_path = f"/api/v1/platform/operator/accounts/{org}/packs"

            async def pay(worker: str, reference: str) -> dict:
                async with httpx.AsyncClient(timeout=60) as direct:
                    answer = await direct.post(
                        worker + pack_path, headers=operator,
                        json={"seconds": 60, "reference": reference},
                    )  # fmt: skip
                answer.raise_for_status()
                return answer.json()

            different = await asyncio.gather(
                *(
                    pay(workers[i % len(workers)], f"pay-{run_id}-{i}")
                    for i in range(16)
                )
            )
            same = await asyncio.gather(
                *(
                    pay(workers[i % len(workers)], f"pay-{run_id}-same")
                    for i in range(8)
                )
            )
            end = await pay(workers[0], f"pay-{run_id}-same")
            report.evidence["packs"] = {
                "added_of_16_different": sum(a["added"] for a in different),
                "added_of_8_same": sum(a["added"] for a in same),
                "pack_seconds": end["pack_seconds"], "packs_added": end["packs_added"],
            }  # fmt: skip
            report.check(
                "Step 3: 16 different payments, 8 to each process at the same "
                "moment, add 16 packs; one payment that is reported 8 times "
                "adds one pack",
                sum(a["added"] for a in different) == 16
                and sum(a["added"] for a in same) == 1
                and end["pack_seconds"] == 17 * 60
                and end["packs_added"] == 17,
                str(report.evidence["packs"]),
            )

            # --- Step 4: the addresses of the processes -----------------------
            async with httpx.AsyncClient(timeout=20) as direct:
                by_proxy = [
                    (
                        await direct.get(f"{args.base_url}/w/{i}/api/v1/health")
                    ).status_code
                    for i in range(len(workers))
                ]
                wrong = (
                    await direct.get(f"{workers[0]}/w/1/api/v1/health")
                ).status_code
                internal = "/api/v1/platform/internal/live-calls/1"
                no_proof = (await direct.get(args.base_url + internal)).status_code
                bad_proof = (
                    await direct.get(
                        f"{args.base_url}/w/1{internal}",
                        headers={"X-Platform-Internal": "0" * 64},
                    )
                ).status_code
            report.check(
                "Step 4: the proxy sends an address of a process to that "
                "process; process 0 refuses an address of process 1; the "
                "progress address between processes refuses a request with "
                "no proof or a wrong proof",
                by_proxy == [200] * len(workers)
                and wrong == 421
                and no_proof in (404, 422)
                and bad_proof == 404,
                f"by the proxy: HTTP {by_proxy}; wrong process: HTTP {wrong}; "
                f"no proof: HTTP {no_proof}; wrong proof: HTTP {bad_proof}",
            )
        finally:
            await phone.hang_up()
            if clinic:
                closed = await http.post(
                    f"/api/v1/platform/operator/accounts/{clinic['organization_id']}/close",
                    headers=operator,
                )
                print(f"closed the account: HTTP {closed.status_code}")
            await phone.twilio.aclose()
            await store.aclose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.getenv("VERIFY_BASE_URL", "http://localhost:8011"),
        help="The proxy in front of the web processes.",
    )
    parser.add_argument(
        "--workers",
        default=os.getenv(
            "VERIFY_WORKERS", "http://localhost:8000,http://localhost:8001"
        ),
        help="The web processes, in the order of their index.",
    )
    parser.add_argument("--redis-url", default=os.getenv("REDIS_URL", ""))
    parser.add_argument(
        "--operator-token", default=os.getenv("PLATFORM_OPERATOR_TOKEN", "")
    )
    parser.add_argument("--test-phone", default=os.getenv("VERIFY_TEST_PHONE", ""))
    parser.add_argument(
        "--twilio-account-sid", default=os.getenv("PLATFORM_TWILIO_ACCOUNT_SID", "")
    )
    parser.add_argument(
        "--twilio-auth-token", default=os.getenv("PLATFORM_TWILIO_AUTH_TOKEN", "")
    )
    parser.add_argument("--out", default="platform_verification/results/multi_process")
    args = parser.parse_args()
    required = (
        args.operator_token, args.test_phone, args.redis_url,
        args.twilio_account_sid, args.twilio_auth_token,
    )  # fmt: skip
    if not all(required) or len(args.workers.split(",")) != 2:
        print("Set the operator token, the test number, REDIS_URL, the Twilio "
              "credentials, and two web processes. See --help.")  # fmt: skip
        return 2
    report = Report()
    started = time.monotonic()
    try:
        asyncio.run(run(args, report))
    finally:
        report.evidence["seconds"] = round(time.monotonic() - started)
        write_report(report, Path(args.out))
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
