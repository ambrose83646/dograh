"""The limits for calls at the same time: one account, and all accounts.

Two people, each with an assistant and a caller ID, place real calls that
stay on hold. The service runs with a limit of 3 calls for one account and
4 calls for all accounts together.

How the limits can fail (written before the code):

 1. An account starts more calls at the same time than its limit.
 2. Two accounts together start more calls than the limit for all accounts,
    because each account is below its own limit.
 3. A refused call still makes the phone ring, or leaves a call record.
 4. A refused call uses a place for a call ("slot"), so later calls are
    refused with fewer calls open than the limit.
 5. The refusal does not say what to do, or says the same thing for the two
    limits, so the assistant tells the user the wrong cause.
 6. A refused call uses call minutes or counts for the daily call limit.
 7. The place of a call that ended is not given back, so the service stays
    "full" with no call open.
 8. The limit for all accounts blocks one account for good while the other
    account has no calls.
 9. The account status does not show the limit, so the assistant cannot
    plan a group of calls.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from load_test import connect_assistant
from oauth_sign_in import session, tool
from verify import HOLD_SCRIPT, HOLD_TASK, Report, TestPhone

ACCOUNT_LIMIT = 3
ALL_LIMIT = 4
OPEN = ("ringing", "in_progress")


async def run(args, report: Report) -> None:
    lena_phone = TestPhone(
        args.test_phone, args.twilio_account_sid, args.twilio_auth_token
    )
    omar_phone = TestPhone(
        args.shop_phone, args.twilio_account_sid, args.twilio_auth_token
    )
    mcp_url = args.base_url + "/mcp"
    operator = {"X-Operator-Token": args.operator_token}
    made: list[int] = []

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

        async def person(phone: TestPhone) -> tuple[str, int]:
            """A new account with an assistant and a verified caller ID."""
            me = {"phone_number": phone.number}
            (await op("POST", "phone-identities/release", **me)).raise_for_status()
            account = await connect_assistant(
                SimpleNamespace(base_url=args.base_url), http, api, op, phone
            )
            token, organization_id = account["access_token"], account["organization_id"]
            made.append(organization_id)
            await phone.answer_with_code("000000")
            started = await tool(mcp_url, token, "start_caller_id_verification", **me)
            await phone.answer_with_code(started["validation_code"])
            for _ in range(16):
                await asyncio.sleep(5)
                status = await tool(mcp_url, token, "get_account_status")
                if status["setup"]["done"]:
                    break
            await phone.hang_up()
            return token, organization_id

        async def place(token: str, to: str) -> dict:
            return await tool(
                mcp_url,
                token,
                "place_call",
                phone_number=to,
                task=HOLD_TASK,
                on_behalf_of="Lena Fischer",
                call_reason="to ask about opening hours",
            )

        async def all_calls(token: str) -> list[dict]:
            async with session(mcp_url, token) as client:
                result = await client.call_tool("list_calls", {"limit": 50})
            structured = result.structured_content or {}
            if isinstance(structured.get("result"), list):
                return structured["result"]
            found: list[dict] = []
            for block in result.content:
                value = json.loads(block.text)
                found += value if isinstance(value, list) else [value]
            return found

        async def open_calls(token: str) -> list[dict]:
            return [c for c in await all_calls(token) if c["status"] in OPEN]

        try:
            (await op("POST", "oauth/reset-limits")).raise_for_status()
            lena, lena_org = await person(lena_phone)
            omar, omar_org = await person(omar_phone)
            # Each person calls the phone of the other. The phones play a line
            # that keeps the caller on hold, so the calls stay open.
            await lena_phone.answer_with_script(HOLD_SCRIPT)
            await omar_phone.answer_with_script(HOLD_SCRIPT)

            status = await tool(mcp_url, lena, "get_account_status")
            report.check(
                "The account status shows the most calls at the same time",
                status.get("max_calls_at_the_same_time") == ACCOUNT_LIMIT,
                f"max_calls_at_the_same_time: {status.get('max_calls_at_the_same_time')}",
            )

            # --- One account: 3 calls start, the next is refused -------------
            first = [await place(lena, omar_phone.number) for _ in range(ACCOUNT_LIMIT)]
            over = await place(lena, omar_phone.number)
            await asyncio.sleep(8)
            lena_open = await open_calls(lena)
            report.evidence["account_limit_refusal"] = over
            report.check(
                f"An account starts {ACCOUNT_LIMIT} calls at the same time, and "
                "the next call is refused with the cause and what to do",
                all("call_id" in c for c in first)
                and "call_id" not in over
                and f"{ACCOUNT_LIMIT} calls in progress" in str(over.get("refused"))
                and "end_call" in str(over.get("refused"))
                and len(lena_open) == ACCOUNT_LIMIT,
                f"{sum('call_id' in c for c in first)} started; open now: "
                f"{len(lena_open)}; refusal: {str(over.get('refused'))[:130]}",
            )

            # --- All accounts: 4 calls, the next is refused -------------------
            fourth = await place(omar, lena_phone.number)
            full = await place(omar, lena_phone.number)
            await asyncio.sleep(6)
            omar_open = await open_calls(omar)
            report.evidence["all_accounts_refusal"] = full
            report.check(
                f"A second account starts call number {ALL_LIMIT} of the "
                "service. Its next call is refused, with 1 call of its own "
                "open, and the refusal says that the service is full, not "
                "the account",
                "call_id" in fourth
                and "call_id" not in full
                and "All phone lines" in str(full.get("refused"))
                and "calls in progress" not in str(full.get("refused"))
                and len(omar_open) == 1,
                f"open: {len(lena_open)} + {len(omar_open)}; refusal: "
                f"{str(full.get('refused'))[:130]}",
            )

            # --- Refused calls cost nothing and leave nothing ------------------
            listed = await all_calls(omar)
            after = await tool(mcp_url, omar, "get_account_status")
            more = [await place(omar, lena_phone.number) for _ in range(3)]
            still = await open_calls(omar)
            report.check(
                "The refused calls made no call record and used no minutes, "
                "and 3 more refused requests do not change that",
                len(listed) == 1
                and after["minutes_used"] == 0
                and all("call_id" not in c for c in more)
                and len(still) == 1,
                f"records of the second account: {len(listed)}; minutes used: "
                f"{after['minutes_used']}; 3 more requests: "
                f"{sum('call_id' in c for c in more)} started",
            )

            # --- A call that ended gives its place back ------------------------
            ended = await tool(mcp_url, lena, "end_call", call_id=first[0]["call_id"])
            began = time.time()
            again: dict = {}
            while time.time() < began + 30:
                again = await place(omar, lena_phone.number)
                if "call_id" in again:
                    break
                await asyncio.sleep(3)
            took = time.time() - began
            # The refused requests before must not have used places: the
            # service is full again with exactly 4 calls.
            full_again = await place(lena, omar_phone.number)
            await asyncio.sleep(5)
            counts = (len(await open_calls(lena)), len(await open_calls(omar)))
            report.check(
                "After one call ended, the service takes one more call in a "
                "few seconds, and is full again with 4 calls open",
                ended.get("ended_now") is True
                and "call_id" in again
                and "All phone lines" in str(full_again.get("refused"))
                and counts == (2, 2),
                f"new call after {took:.0f} s; open calls: {counts[0]} + "
                f"{counts[1]}; next request: {str(full_again.get('refused'))[:70]}",
            )

            # --- All calls ended: each account can call again ------------------
            for token in (lena, omar):
                for call in await open_calls(token):
                    await tool(mcp_url, token, "end_call", call_id=call["call_id"])
            began = time.time()
            last: dict = {}
            while time.time() < began + 30:
                last = await place(lena, omar_phone.number)
                if "call_id" in last:
                    break
                await asyncio.sleep(3)
            report.check(
                "With all calls ended, an account can call again",
                "call_id" in last,
                f"after {time.time() - began:.0f} s: {str(last)[:100]}",
            )
        finally:
            for token in (locals().get("lena"), locals().get("omar")):
                try:
                    for call in await open_calls(token) if token else []:
                        await tool(mcp_url, token, "end_call", call_id=call["call_id"])
                except Exception as exc:  # noqa: BLE001 - the accounts must close
                    print(f"end of calls failed: {exc!r}"[:200])
            await lena_phone.hang_up()
            await omar_phone.hang_up()
            for phone in (lena_phone, omar_phone):
                await op("POST", "phone-identities/release", phone_number=phone.number)
            for organization_id in made:
                closed = await op("POST", f"accounts/{organization_id}/close")
                print(f"closed account {organization_id}: HTTP {closed.status_code}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--operator-url", required=True)
    parser.add_argument("--operator-token", required=True)
    parser.add_argument("--test-phone", required=True)
    parser.add_argument("--shop-phone", required=True)
    parser.add_argument(
        "--twilio-account-sid", default=os.getenv("PLATFORM_TWILIO_ACCOUNT_SID", "")
    )
    parser.add_argument(
        "--twilio-auth-token", default=os.getenv("PLATFORM_TWILIO_AUTH_TOKEN", "")
    )
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    args.base_url = args.base_url.rstrip("/")
    report = Report()
    try:
        asyncio.run(run(args, report))
    except Exception as exc:  # noqa: BLE001 - a crash is a failed run with a report
        report.check(
            "The run finished without an unexpected error", False, repr(exc)[:500]
        )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(
        json.dumps({"checks": report.checks, "evidence": report.evidence}, indent=2)
    )
    lines = [
        "# Limits for calls at the same time",
        "",
        f"Service: `{args.base_url}`. Limits: {ACCOUNT_LIMIT} calls for one "
        f"account, {ALL_LIMIT} calls for all accounts.",
        "",
    ]
    lines += [
        f"- **{'PASS' if c['passed'] else 'FAIL'}** {c['name']}  \n  {c['detail']}"
        for c in report.checks
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
