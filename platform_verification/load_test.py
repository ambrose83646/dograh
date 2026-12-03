"""How many calls at the same time the service holds with good quality.

One account places real calls to a test phone that plays a shop. The shop
asks and answers in turns, so each call is a full conversation with speech
recognition, the language model and the voice. The run keeps a set number of
calls open at the same time, and makes that number larger in steps.

The quality is measured from the outside. In each turn the test phone records
what the agent says. The recording starts when the shop stops speaking, so
the silence at its start is the time that a person waits for the agent.

The run stops at the first step where the quality is bad, and ends all of
its calls.

How the service can fail under load (written before the code):

 1. The agent answers late: the one API process cannot keep up, and each
    person waits seconds for a reply.
 2. The agent's voice has breaks: audio frames come late.
 3. The agent does not answer at all in a turn.
 4. Calls are refused or do not get to the other phone.
 5. Calls end early with an error.
 6. The health check of the service is slow or fails, so the operator's
    monitor or the proxy sees the service as down.
 7. A provider (Twilio, speech recognition, language model, voice) refuses
    calls above its own limit before the server is full.

How the measurement can be wrong (written before the code):

 8. The run does not hold the set number of calls, so a step measures less
    load than its name says. The report gives the measured number.
 9. A step is measured while its calls still start. The measure time starts
    only when the calls are open.
10. The run itself loads the service with status requests. It reads the
    state of the calls from Twilio, and reads the results after the test.
11. A crash leaves calls open, which costs money. The calls end in all
    cases, also after an error.
12. The run costs more than planned. It has a limit for the number of calls
    and for its time.
13. A bad first step is used as the reference, so all later steps look
    good. The reference also has fixed limits.
"""

import argparse
import asyncio
import io
import json
import os
import random
import re
import secrets
import statistics
import sys
import time
import urllib.parse
import wave
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import numpy

sys.path.insert(0, str(Path(__file__).parent))
from oauth_sign_in import Host, pkce, tool
from verify import TestPhone

CALLBACK = "cursor://anysphere.cursor-mcp/oauth/callback"
TASK = (
    "Call Bright Bikes and ask for the opening hours of each day of the week. "
    "Ask about one day in each question, from Monday to Sunday. After the "
    "answer for Sunday, say thank you and end the call."
)
HELLO = "Bright Bikes, hello."
ANSWER = (
    "We are open from nine to five on that day. Which other day do you want to know?"
)
# The longest time that the test phone records the agent in one turn.
TURN_SECONDS = 20
# The test phone goes on after this time with no sound. So a wait for the
# agent that is longer than this is a turn with no reply.
SILENCE_SECONDS = 5
ENDED = ("completed", "failed", "busy", "no-answer", "canceled")
# Fixed limits for good quality, used with the limits from the first step.
MAX_REPLY_P90 = 4.0
MAX_HEALTH_P95 = 1.0


def echo(body: str) -> str:
    return "https://twimlets.com/echo?Twiml=" + urllib.parse.quote(
        f"<Response>{body}</Response>", safe=""
    )


def record(action: str | None) -> str:
    """Record the agent's turn from the moment the shop stops speaking."""
    to = f' action="{action.replace("&", "&amp;")}"' if action else ""
    return (
        f'<Record playBeep="false" timeout="{SILENCE_SECONDS}" maxLength="{TURN_SECONDS}" '
        f'trim="do-not-trim" method="GET"{to}/>'
    )


def shop_script() -> str:
    # The second document has no action: Twilio requests it again after each
    # turn, so the shop answers until the agent ends the call.
    again = echo(f"<Say>{ANSWER}</Say>" + record(None))
    return f"<Say>{HELLO}</Say>" + record(again)


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p * (len(ordered) - 1))))]


def analyze_wav(data: bytes) -> dict:
    """The wait before the agent speaks, and the breaks in its speech."""
    with wave.open(io.BytesIO(data)) as audio:
        rate = audio.getframerate()
        samples = numpy.frombuffer(
            audio.readframes(audio.getnframes()), dtype=numpy.int16
        ).astype(numpy.float64)
        if audio.getnchannels() > 1:
            samples = samples.reshape(-1, audio.getnchannels()).mean(axis=1)
    frame = rate // 50  # 20 ms
    count = len(samples) // frame
    if count == 0:
        return {
            "seconds": 0.0,
            "reply_seconds": None,
            "speech_seconds": 0.0,
            "breaks": 0,
        }
    energy = numpy.sqrt(
        (samples[: count * frame].reshape(count, frame) ** 2).mean(axis=1)
    )
    loud = energy > max(150.0, 0.08 * float(numpy.percentile(energy, 95)))
    start = None
    for i in range(count - 2):
        if loud[i] and loud[i + 1] and loud[i + 2]:
            start = i
            break
    seconds = count * 0.02
    if start is None:
        return {
            "seconds": seconds,
            "reply_seconds": None,
            "speech_seconds": 0.0,
            "breaks": 0,
        }
    last = int(numpy.nonzero(loud)[0][-1])
    breaks = 0
    run = 0
    for i in range(start, last + 1):
        if loud[i]:
            # A break is 40 to 160 ms with no sound inside the speech.
            breaks += 2 <= run <= 8
            run = 0
        else:
            run += 1
    return {
        "seconds": seconds,
        "reply_seconds": round(start * 0.02, 2),
        "speech_seconds": round((last - start + 1) * 0.02, 2),
        "breaks": breaks,
    }


class Twilio:
    def __init__(self, phone: TestPhone, shop_number: str) -> None:
        self.http = phone.twilio
        self.sid = phone.account_sid
        self.shop = shop_number

    async def shop_calls(self, since: float) -> list[dict]:
        """Calls that came to the shop phone since ``since``."""
        day = datetime.fromtimestamp(since, UTC).strftime("%Y-%m-%d")
        found: list[dict] = []
        path = f"/Accounts/{self.sid}/Calls.json"
        params: dict | None = {"To": self.shop, "StartTime>": day, "PageSize": 1000}
        while path:
            response = await self.http.get(path, params=params)
            response.raise_for_status()
            body = response.json()
            found += body["calls"]
            path, params = body.get("next_page_uri"), None
            if path:
                path = path.removeprefix("/2010-04-01")
        return [
            c
            for c in found
            if c["direction"] == "inbound"
            and parsedate_to_datetime(c["date_created"]).timestamp() >= since - 2
        ]

    async def end(self, call_sid: str) -> None:
        await self.http.post(
            f"/Accounts/{self.sid}/Calls/{call_sid}.json", data={"Status": "completed"}
        )

    async def turns(self, call_sid: str) -> list[dict]:
        response = await self.http.get(
            f"/Accounts/{self.sid}/Recordings.json",
            params={"CallSid": call_sid, "PageSize": 100},
        )
        response.raise_for_status()
        return response.json()["recordings"]

    async def wav(self, recording_sid: str) -> bytes:
        for _ in range(4):
            response = await self.http.get(
                f"/Accounts/{self.sid}/Recordings/{recording_sid}.wav"
            )
            if response.status_code == 200:
                return response.content
            await asyncio.sleep(3)
        response.raise_for_status()
        return b""


async def connect_assistant(args, http, api, op, phone: TestPhone) -> dict:
    """A person adds DanaDial to an assistant. Returns the tokens and the account."""
    server = (
        await http.get(args.base_url + "/.well-known/oauth-authorization-server")
    ).json()
    host = Host(http, server, CALLBACK)
    (await host.register("Load test host")).raise_for_status()
    verifier, challenge = pkce()
    state = secrets.token_urlsafe(8)
    first = await host.start(challenge, state)
    consent_url = first.headers["location"]
    page = await http.get(consent_url)
    organization_id = None
    if page.status_code == 303:
        # The service requires the sign-in of the web site.
        me = {"phone_number": phone.number}
        seen = set(await phone.texts())
        (await api.post("/api/v1/platform/auth/start", json=me)).raise_for_status()
        codes = await phone.new_codes(seen, wait=75)
        signed_in = await api.post(
            "/api/v1/platform/auth/verify", json={**me, "code": codes[0]}
        )
        signed_in.raise_for_status()
        organization_id = signed_in.json()["user"]["organization_id"]
        request_id = parse_qs(urlsplit(consent_url).query)["request"][0]
        allowed = await api.post(
            f"/api/v1/platform/oauth/consent/{request_id}",
            json={"decision": "allow"},
            headers={"Authorization": f"Bearer {signed_in.json()['token']}"},
        )
        allowed.raise_for_status()
        where = allowed.json()["redirect_to"]
    else:
        before = set((await op("GET", "oauth/summary")).json()["organization_ids"])
        back = await host.decide(consent_url, "allow")
        where = back.headers["location"]
    code = parse_qs(urlsplit(where).query)["code"][0]
    tokens = await host.token(
        grant_type="authorization_code",
        code=code,
        redirect_uri=CALLBACK,
        code_verifier=verifier,
    )
    tokens.raise_for_status()
    token = tokens.json()["access_token"]
    await tool(args.base_url + "/mcp", token, "get_account_status")
    if organization_id is None:
        (organization_id,) = (
            set((await op("GET", "oauth/summary")).json()["organization_ids"]) - before
        )
    return {"access_token": token, "organization_id": organization_id}


async def setup(args, http, api, op, phone: TestPhone) -> dict:
    me = {"phone_number": phone.number}
    (await op("POST", "oauth/reset-limits")).raise_for_status()
    (await op("POST", "phone-identities/release", **me)).raise_for_status()
    await op("POST", "phone-identities/reset-code-limit", **me)
    account = await connect_assistant(args, http, api, op, phone)
    organization_id = account["organization_id"]
    print(f"account {organization_id}")
    (
        await op(
            "PUT",
            f"accounts/{organization_id}/allowance",
            free_seconds=args.minutes * 60,
        )
    ).raise_for_status()
    mcp_url = args.base_url + "/mcp"
    await phone.answer_with_code("000000")
    started = await tool(
        mcp_url, account["access_token"], "start_caller_id_verification", **me
    )
    if "validation_code" not in started:
        raise RuntimeError(f"caller ID check did not start: {started}")
    await phone.answer_with_code(started["validation_code"])
    status: dict = {}
    for _ in range(16):
        await asyncio.sleep(5)
        status = await tool(mcp_url, account["access_token"], "get_account_status")
        if status.get("setup", {}).get("done"):
            break
    await phone.hang_up()
    if not status.get("can_call"):
        raise RuntimeError(f"the account cannot call: {status.get('blocked_reason')}")
    if args.after_setup_cmd:
        command = args.after_setup_cmd.replace("{org}", str(organization_id))
        process = await asyncio.create_subprocess_shell(
            command, stdin=asyncio.subprocess.DEVNULL
        )
        if await process.wait() != 0:
            raise RuntimeError("the command after the setup failed")
    account["status"] = {
        key: status.get(key)
        for key in ("can_call", "daily_call_limit", "minutes_total", "max_call_minutes")
    }
    return account


class Load:
    """Keeps a set number of calls open, and records what happens."""

    def __init__(self, args, account: dict, twilio: Twilio, http) -> None:
        self.args = args
        self.token = account["access_token"]
        self.twilio = twilio
        self.http = http
        self.started = time.time()
        self.target = 0
        self.placed: list[dict] = []  # {"at", "call_id" or "error"}
        self.pending = 0
        self.health: list[tuple[float, float | None]] = []
        self.stats: list[tuple[float, str]] = []
        self.calls: list[dict] = []  # newest view of the shop's calls
        self.open_now = 0
        self.open_samples: list[tuple[float, int]] = []
        self.stop = False
        self.emergency = ""

    # --- what the run knows -------------------------------------------------
    def placed_ok(self, before: float | None = None) -> int:
        return sum(
            1
            for p in self.placed
            if "call_id" in p and (before is None or p["at"] < before)
        )

    def estimate_open(self) -> int:
        """Calls that are open or still on their way to the shop."""
        seen = len(self.calls)
        lost = max(0, self.placed_ok(time.time() - 60) - seen)
        on_the_way = max(0, self.placed_ok() - seen - lost)
        return self.open_now + on_the_way + self.pending

    # --- background work ----------------------------------------------------
    async def place_one(self) -> None:
        self.pending += 1
        entry: dict = {"at": time.time()}
        try:
            placed = await tool(
                self.args.base_url + "/mcp",
                self.token,
                "place_call",
                phone_number=self.twilio.shop,
                task=TASK,
                on_behalf_of="Lena Fischer",
                call_reason="to ask about opening hours",
            )
            if "call_id" in placed:
                entry["call_id"] = placed["call_id"]
            else:
                entry["error"] = json.dumps(placed)[:300]
        except Exception as exc:  # noqa: BLE001 - a failed request is a result
            entry["error"] = repr(exc)[:300]
        entry["seconds"] = round(time.time() - entry["at"], 2)
        self.placed.append(entry)
        self.pending -= 1

    async def keep_open(self) -> None:
        tasks: set[asyncio.Task] = set()
        while not self.stop:
            if (
                self.estimate_open() < self.target
                and self.pending < 4
                and len(self.placed) + self.pending < self.args.max_calls
            ):
                task = asyncio.create_task(self.place_one())
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            # Twilio starts about one call each second for an account.
            await asyncio.sleep(1.0)
        if tasks:
            await asyncio.wait(tasks, timeout=30)

    async def watch_calls(self) -> None:
        while not self.stop:
            try:
                self.calls = await self.twilio.shop_calls(self.started)
                self.open_now = sum(c["status"] not in ENDED for c in self.calls)
                self.open_samples.append((time.time(), self.open_now))
            except Exception as exc:  # noqa: BLE001
                print(f"    Twilio list failed: {exc!r}"[:160])
            await asyncio.sleep(4)

    async def watch_health(self) -> None:
        failed = 0
        while not self.stop:
            begin = time.time()
            try:
                response = await self.http.get(self.args.health_url, timeout=5)
                took = time.time() - begin if response.status_code == 200 else None
            except Exception:  # noqa: BLE001
                took = None
            self.health.append((begin, took))
            failed = failed + 1 if took is None else 0
            if failed >= 5 and not self.emergency:
                self.emergency = "the health check failed 5 times in sequence"
            await asyncio.sleep(2)

    async def watch_stats(self) -> None:
        while not self.stop and self.args.stats_cmd:
            try:
                process = await asyncio.create_subprocess_shell(
                    self.args.stats_cmd,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                out, _ = await asyncio.wait_for(process.communicate(), 20)
                self.stats.append((time.time(), " ".join(out.decode().split())[:200]))
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(8)

    # --- one step -----------------------------------------------------------
    async def measure(self, begin: float, end: float, sample: int, ramp: float) -> dict:
        """The quality in the time from ``begin`` to ``end``."""
        calls = [
            c
            for c in self.calls
            if c.get("start_time")
            and parsedate_to_datetime(c["start_time"]).timestamp() < end
            and (
                c["status"] not in ENDED
                or not c.get("end_time")
                or parsedate_to_datetime(c["end_time"]).timestamp() > begin
            )
        ]
        random.shuffle(calls)
        turns: list[dict] = []
        gate = asyncio.Semaphore(8)

        async def one_turn(recording: dict) -> None:
            async with gate:
                try:
                    result = analyze_wav(await self.twilio.wav(recording["sid"]))
                except Exception as exc:  # noqa: BLE001
                    result = {"error": repr(exc)[:120]}
            turns.append({"recording": recording["sid"], **result})

        for call in calls[:sample]:
            recordings = [
                r
                for r in await self.twilio.turns(call["sid"])
                if r.get("start_time")
                and begin <= parsedate_to_datetime(r["start_time"]).timestamp() < end
                and r.get("status") == "completed"
            ]
            await asyncio.gather(*(one_turn(r) for r in recordings))
        measured = [t for t in turns if "error" not in t]
        replies = [
            t["reply_seconds"] for t in measured if t["reply_seconds"] is not None
        ]
        # A short recording with no sound is the end of a call, not a turn.
        measured = [
            t
            for t in measured
            if t["reply_seconds"] is not None or t["seconds"] >= SILENCE_SECONDS - 0.5
        ]
        silent = sum(t["reply_seconds"] is None for t in measured)
        speech = sum(t["speech_seconds"] for t in measured)
        health = [took for at, took in self.health if begin <= at < end]
        health_ok = [took for took in health if took is not None]
        placed = [p for p in self.placed if ramp <= p["at"] < end]
        open_counts = [n for at, n in self.open_samples if begin <= at < end]
        cpu = [
            float(m.group(1))
            for at, line in self.stats
            if begin <= at < end and (m := re.search(r"([\d.]+)%", line))
        ]
        return {
            "calls_open_mean": round(statistics.mean(open_counts), 1)
            if open_counts
            else None,
            "calls_open_min": min(open_counts) if open_counts else None,
            "calls_sampled": min(len(calls), sample),
            "turns": len(measured),
            "reply_p50": percentile(replies, 0.5),
            "reply_p90": percentile(replies, 0.9),
            "reply_max": max(replies) if replies else None,
            "turns_with_no_reply": silent,
            "breaks_per_10_s_of_speech": round(
                10 * sum(t["breaks"] for t in measured) / speech, 2
            )
            if speech
            else None,
            "health_p95": percentile(health_ok, 0.95),
            "health_failed": len(health) - len(health_ok),
            "calls_placed": len(placed),
            "calls_refused": sum("error" in p for p in placed),
            "refusals": sorted({p["error"][:160] for p in placed if "error" in p})[:3],
            "api_cpu_percent_mean": round(statistics.mean(cpu), 1) if cpu else None,
            "api_cpu_percent_max": max(cpu) if cpu else None,
        }


def verdict(step: dict, first: dict | None) -> list[str]:
    """Why the quality of this step is bad. Empty: the quality is good."""
    bad = []
    p90, p50 = step["reply_p90"], step["reply_p50"]
    if step["turns"] < 5 or p90 is None:
        return [f"only {step['turns']} turns were measured"]
    limit = MAX_REPLY_P90
    if first and first is not step and first["reply_p90"] is not None:
        limit = min(limit, max(2 * first["reply_p90"], first["reply_p90"] + 1.5))
        if p50 > first["reply_p50"] + 1.0:
            bad.append(
                f"the usual wait for the agent is {p50} s, {first['reply_p50']} s at the start"
            )
    if p90 > limit:
        bad.append(
            f"1 turn in 10 waits more than {p90} s for the agent (limit {limit:.1f} s)"
        )
    if step["turns_with_no_reply"] > 0.05 * step["turns"]:
        bad.append(
            f"the agent did not answer in {step['turns_with_no_reply']} of {step['turns']} turns"
        )
    if step["health_failed"] or (step["health_p95"] or 0) > MAX_HEALTH_P95:
        bad.append(
            f"the health check is slow or failed (p95 {step['health_p95']} s, "
            f"{step['health_failed']} failed)"
        )
    if step["calls_refused"] > 0.1 * max(1, step["calls_placed"]):
        bad.append(
            f"{step['calls_refused']} of {step['calls_placed']} calls were refused"
        )
    if (
        step["calls_open_mean"] is not None
        and step["calls_open_mean"] < 0.7 * step["target"]
    ):
        bad.append(
            f"only {step['calls_open_mean']} calls were open of {step['target']}"
        )
    return bad


async def run_load(
    args, account: dict, twilio: Twilio, http, shop: TestPhone, out: Path
) -> dict:
    load = Load(args, account, twilio, http)
    await shop.answer_with_script(shop_script())
    watchers = [
        asyncio.create_task(work())
        for work in (
            load.keep_open,
            load.watch_calls,
            load.watch_health,
            load.watch_stats,
        )
    ]
    steps: list[dict] = []
    stopped = ""
    try:
        for target in args.steps:
            load.target = target
            begin = time.time()
            # The measure time starts when the calls are open.
            while (
                load.open_now < 0.9 * target
                and time.time() < begin + 60 + 2 * target
                and not load.emergency
            ):
                await asyncio.sleep(2)
            ready = time.time()
            print(
                f"step {target}: {load.open_now} calls open after {ready - begin:.0f} s"
            )
            while time.time() < ready + args.step_seconds and not load.emergency:
                await asyncio.sleep(2)
                if time.time() - load.started > args.max_minutes * 60:
                    load.emergency = (
                        f"the run is longer than {args.max_minutes} minutes"
                    )
            end = time.time()
            # Twilio needs a moment to save the last recordings.
            await asyncio.sleep(6)
            step = {
                "target": target,
                "begin": ready,
                "end": end,
                "seconds_until_calls_open": round(ready - begin),
            }
            step.update(await load.measure(ready, end, args.sample, begin))
            step["bad"] = verdict(step, steps[0] if steps else None)
            steps.append(step)
            (out / "steps.json").write_text(json.dumps(steps, indent=2))
            print(
                f"step {target}: {json.dumps({k: v for k, v in step.items() if k not in ('begin', 'end')})}"
            )
            if load.emergency:
                stopped = load.emergency
                break
            if step["bad"]:
                stopped = f"bad quality at {target} calls: " + "; ".join(step["bad"])
                break
            if len(load.placed) >= args.max_calls:
                stopped = f"the limit of {args.max_calls} calls for this run"
                break
    finally:
        load.target = 0
        load.stop = True
        await shop.hang_up()
        ended = 0
        for _ in range(3):
            try:
                for call in await twilio.shop_calls(load.started):
                    if call["status"] not in ENDED:
                        await twilio.end(call["sid"])
                        ended += 1
            except Exception as exc:  # noqa: BLE001
                print(f"end of calls failed: {exc!r}"[:160])
            await asyncio.sleep(5)
        print(f"ended {ended} open calls")
        await asyncio.gather(*watchers, return_exceptions=True)
    return {
        "steps": steps,
        "stopped": stopped,
        "placed": load.placed,
        "shop_calls": [
            {
                k: c.get(k)
                for k in ("sid", "status", "duration", "start_time", "end_time")
            }
            for c in await twilio.shop_calls(load.started)
        ],
        "stats": load.stats,
        "health": load.health,
        "started": load.started,
    }


async def call_results(args, account: dict, placed: list[dict]) -> list[dict]:
    """What the service recorded for each call. Read after the load is gone."""
    gate = asyncio.Semaphore(3)
    found: list[dict] = []

    async def one(call_id: int) -> None:
        async with gate:
            try:
                r = await tool(
                    args.base_url + "/mcp",
                    account["access_token"],
                    "get_call_result",
                    call_id=call_id,
                )
            except Exception as exc:  # noqa: BLE001
                r = {"refused": repr(exc)[:200]}
        text = r.get("transcript") or ""
        found.append(
            {
                "call_id": call_id,
                "status": r.get("status"),
                "disposition": r.get("disposition"),
                "duration_seconds": r.get("duration_seconds"),
                "has_result": bool(r.get("result")),
                "agent_turns": text.count("] assistant:"),
                "days_asked": sum(
                    day in text.lower()
                    for day in (
                        "monday",
                        "tuesday",
                        "wednesday",
                        "thursday",
                        "friday",
                        "saturday",
                        "sunday",
                    )
                ),
                "error": r.get("refused"),
            }
        )

    await asyncio.gather(*(one(p["call_id"]) for p in placed if "call_id" in p))
    return sorted(found, key=lambda c: c["call_id"])


def write_report(
    args, out: Path, result: dict, results: list[dict], account: dict
) -> None:
    steps = result["steps"]
    good = [s["target"] for s in steps if not s["bad"]]
    lines = [
        "# Load test: calls at the same time",
        "",
        f"Service: `{args.base_url}`  ",
        f"Start: {datetime.fromtimestamp(result['started'], UTC).isoformat(timespec='seconds')}  ",
        f"Each step: {args.step_seconds} s of measure time after the calls are open.",
        "",
        f"**Largest step with good quality: {max(good) if good else 'none'} calls.**  ",
        f"Stop: {result['stopped'] or 'all steps ran'}",
        "",
        "| Calls set | Calls open (mean) | Turns | Wait for agent, usual (s) | Wait, 1 in 10 (s) | Longest wait (s) | Turns with no reply | Voice breaks per 10 s | Health p95 (s) | Calls refused | API CPU % (mean / max) | Quality |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in steps:
        lines.append(
            f"| {s['target']} | {s['calls_open_mean']} | {s['turns']} | {s['reply_p50']} | "
            f"{s['reply_p90']} | {s['reply_max']} | {s['turns_with_no_reply']} | "
            f"{s['breaks_per_10_s_of_speech']} | "
            f"{None if s['health_p95'] is None else round(s['health_p95'], 2)} | "
            f"{s['calls_refused']} of {s['calls_placed']} | "
            f"{s['api_cpu_percent_mean']} / {s['api_cpu_percent_max']} | "
            f"{'good' if not s['bad'] else 'BAD: ' + '; '.join(s['bad'])} |"
        )
    placed = result["placed"]
    ok = [p for p in placed if "call_id" in p]
    shop = result["shop_calls"]
    lines += [
        "",
        "## Calls",
        "",
        f"- Requests to place a call: {len(placed)}; accepted: {len(ok)}.",
        f"- Calls that got to the test phone: {len(shop)}; "
        f"total time {sum(int(c['duration'] or 0) for c in shop) / 60:.0f} minutes.",
    ]
    if results:
        states: dict[str, int] = {}
        for c in results:
            key = f"{c['status']} / {c['disposition']}"
            states[key] = states.get(key, 0) + 1
        full = sum(c["days_asked"] >= 6 for c in results)
        lines += [
            f"- Calls in which the agent asked about 6 or 7 days: {full} of {len(results)} "
            "(calls that the run ended at the end are in the rest).",
            "- State of the calls in the service: "
            + ", ".join(f"{k}: {v}" for k, v in sorted(states.items())),
        ]
    refusals = sorted({p["error"][:200] for p in placed if "error" in p})
    if refusals:
        lines += ["- Refusals: " + " | ".join(refusals[:5])]
    lines += [
        "",
        "## How to read this",
        "",
        "- *Wait for agent*: the silence from the end of the other person's words "
        "to the first sound of the agent, measured in recordings on the other phone. "
        f"A wait of more than {SILENCE_SECONDS} s is a turn with no reply.",
        "- *Voice breaks*: periods of 40 to 160 ms with no sound inside the agent's speech. "
        "Normal speech has some. Compare the steps.",
        f"- Quality is bad when 1 turn in 10 waits more than {MAX_REPLY_P90} s (or 2 times the first step), "
        "the agent does not answer in more than 5 % of the turns, the health check is slow or fails, "
        "or more than 10 % of the calls are refused.",
        f"- Account {account['organization_id']}: {json.dumps(account.get('status'))}",
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n")


async def run(args) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    phone = TestPhone(args.test_phone, args.twilio_account_sid, args.twilio_auth_token)
    shop = TestPhone(args.shop_phone, args.twilio_account_sid, args.twilio_auth_token)
    twilio = Twilio(shop, shop.number)
    operator = {"X-Operator-Token": args.operator_token}
    account: dict = {}
    async with (
        httpx.AsyncClient(timeout=30, follow_redirects=False) as http,
        httpx.AsyncClient(base_url=args.operator_url, timeout=60) as api,
    ):

        async def op(method: str, path: str, **json_body) -> httpx.Response:
            return await api.request(
                method,
                "/api/v1/platform/operator/" + path,
                headers=operator,
                json=json_body or None,
            )

        try:
            account = await setup(args, http, api, op, phone)
            (out / "account.json").write_text(
                json.dumps({k: v for k, v in account.items() if k != "access_token"})
            )
            result = await run_load(args, account, twilio, http, shop, out)
            (out / "raw.json").write_text(json.dumps(result))
            print("waiting 45 s for the service to save the calls")
            await asyncio.sleep(45)
            results = await call_results(args, account, result["placed"])
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "steps": result["steps"],
                        "stopped": result["stopped"],
                        "calls": results,
                        "placed": [
                            {k: v for k, v in p.items() if k != "at"}
                            | {"at": round(p["at"] - result["started"], 1)}
                            for p in result["placed"]
                        ],
                        "server": result["stats"],
                    },
                    indent=1,
                )
            )
            write_report(args, out, result, results, account)
            print((out / "report.md").read_text())
        finally:
            await shop.hang_up()
            await phone.hang_up()
            if account and not args.keep_account:
                await op("POST", "phone-identities/release", phone_number=phone.number)
                closed = await op(
                    "POST", f"accounts/{account['organization_id']}/close"
                )
                print(
                    f"closed account {account['organization_id']}: HTTP {closed.status_code}"
                )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--operator-url", required=True)
    parser.add_argument("--operator-token", required=True)
    parser.add_argument("--test-phone", required=True)
    parser.add_argument("--shop-phone", required=True)
    parser.add_argument("--steps", default="5,10,20,30,40,60")
    parser.add_argument("--step-seconds", type=int, default=180)
    parser.add_argument("--sample", type=int, default=14)
    parser.add_argument("--max-calls", type=int, default=450)
    parser.add_argument("--max-minutes", type=int, default=40)
    parser.add_argument("--minutes", type=int, default=900)
    parser.add_argument("--health-url", default="")
    parser.add_argument("--after-setup-cmd", default="")
    parser.add_argument("--stats-cmd", default="")
    parser.add_argument("--keep-account", action="store_true")
    parser.add_argument(
        "--twilio-account-sid", default=os.getenv("PLATFORM_TWILIO_ACCOUNT_SID", "")
    )
    parser.add_argument(
        "--twilio-auth-token", default=os.getenv("PLATFORM_TWILIO_AUTH_TOKEN", "")
    )
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    args.base_url = args.base_url.rstrip("/")
    args.steps = [int(s) for s in args.steps.split(",")]
    args.health_url = args.health_url or args.base_url + "/api/v1/health"
    try:
        return asyncio.run(run(args))
    except Exception as exc:  # noqa: BLE001 - a crash is a failed run
        print(f"[FAIL] The run finished without an unexpected error — {exc!r}"[:600])
        return 1


if __name__ == "__main__":
    sys.exit(main())
