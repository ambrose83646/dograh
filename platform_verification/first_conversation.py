"""The first conversation of a new person, with the web site open.

The run repeats a conversation from the live service (2026-12-02). Dana
signs in on the web site with her phone number and selects "Allow" for an
assistant. She asks for a call at once. The assistant starts the phone
check and waits for her to say "done". In that time her browser shows the
dashboard of the web site, which reads the same account. The run makes real
phone calls: the check call of Twilio, and one call to a shop phone.

How this can fail (written before the code):

 1. The web site reads the account after the phone check and before the
    assistant does, and uses up the steps of the first conversation. The
    assistant never gets them. (This occurred on the live service.)
 2. The answer of the phone check does not tell the assistant why it must
    read the status after the code, so the assistant stops there.
 3. The refusal of the early call does not name the phone check, so the
    assistant tells the person that the call "is going out".
 4. The web site, not the assistant, completes the phone check, and the
    assistant then reads an old state: "waiting for the code".
 5. The steps of the first conversation are given two times.
 6. The steps of the first conversation stop the call that the person asked
    for already: the assistant cannot place it after the check.
 7. An assistant never reads the status: it places the call at once after
    the check (the assistant on the live service did this). The person then
    never hears what the service does or the advice about contacts.
 8. The note with the first call comes again with the next call, or the
    status gives the steps again after it.
"""

import argparse
import asyncio
import json
import os
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from oauth_sign_in import Host, pkce, tool
from verify import HOLD_SCRIPT, HOLD_TASK, Report, TestPhone

CALLBACK = "cursor://anysphere.cursor-mcp/oauth/callback"


async def run(args, report: Report) -> None:
    phone = TestPhone(args.test_phone, args.twilio_account_sid, args.twilio_auth_token)
    shop = TestPhone(args.shop_phone, args.twilio_account_sid, args.twilio_auth_token)
    mcp_url = args.base_url + "/mcp"
    operator = {"X-Operator-Token": args.operator_token}
    me = {"phone_number": phone.number}
    made: list[int] = []
    token = None

    async with (
        httpx.AsyncClient(timeout=30, follow_redirects=False) as http,
        httpx.AsyncClient(base_url=args.operator_url, timeout=60) as api,
    ):

        async def op(path: str, **json_body) -> httpx.Response:
            return await api.post(
                "/api/v1/platform/operator/" + path,
                headers=operator,
                json=json_body or None,
            )

        async def assistant(name: str, **arguments) -> dict:
            return await tool(mcp_url, token, name, **arguments)

        async def person(own: TestPhone, host_name: str) -> tuple[str, dict, int]:
            """Sign in on the web site with a phone, then "Allow" there.

            Returns the token of the assistant, the session of the web site,
            and the account.
            """
            number = {"phone_number": own.number}
            (await op("phone-identities/release", **number)).raise_for_status()
            await op("phone-identities/reset-code-limit", **number)
            seen = set(await own.texts())
            sent = await api.post("/api/v1/platform/auth/start", json=number)
            sent.raise_for_status()
            codes = await own.new_codes(seen, wait=75)
            signed_in = await api.post(
                "/api/v1/platform/auth/verify", json={**number, "code": codes[0]}
            )
            signed_in.raise_for_status()
            session = {"Authorization": f"Bearer {signed_in.json()['token']}"}
            server = (
                await http.get(
                    args.base_url + "/.well-known/oauth-authorization-server"
                )
            ).json()
            host = Host(http, server, CALLBACK)
            (await host.register(host_name)).raise_for_status()
            verifier, challenge = pkce()
            first = await host.start(challenge, secrets.token_urlsafe(8))
            request_id = parse_qs(urlsplit(first.headers["location"]).query)["request"][
                0
            ]
            allowed = await api.post(
                f"/api/v1/platform/oauth/consent/{request_id}",
                json={"decision": "allow"},
                headers=session,
            )
            allowed.raise_for_status()
            code = parse_qs(urlsplit(allowed.json()["redirect_to"]).query)["code"][0]
            tokens = await host.token(
                grant_type="authorization_code",
                code=code,
                redirect_uri=CALLBACK,
                code_verifier=verifier,
            )
            tokens.raise_for_status()
            return (
                tokens.json()["access_token"],
                session,
                signed_in.json()["user"]["organization_id"],
            )

        async def check_by_site(
            assistant_token: str, session: dict, own: TestPhone
        ) -> tuple[dict, dict, int]:
            """The assistant starts the phone check and then waits.

            Only the dashboard of the web site reads the account after that.
            Returns the answer of the check, the last view of the web site,
            and the number of its reads.
            """
            await own.answer_with_code("000000")
            started = await tool(
                mcp_url,
                assistant_token,
                "start_caller_id_verification",
                phone_number=own.number,
            )
            await own.answer_with_code(started["validation_code"])
            view: dict = {}
            reads = 0
            for step in range(19):
                await asyncio.sleep(0 if view.get("caller_id") else 5)
                response = await api.get("/api/v1/platform/account", headers=session)
                response.raise_for_status()
                reads += 1
                if view.get("caller_id") and reads >= 3:
                    break
                view = response.json()
            await own.hang_up()
            return started, view, reads

        try:
            (await op("oauth/reset-limits")).raise_for_status()

            # --- Dana signs in on the web site and selects "Allow" -------------
            token, site, organization_id = await person(phone, "Grok Bot")
            made.append(organization_id)

            async def site_account() -> dict:
                response = await api.get("/api/v1/platform/account", headers=site)
                response.raise_for_status()
                return response.json()

            # --- "Call Adam": the assistant tries the call at once -------------
            await site_account()
            early = await assistant(
                "place_call",
                phone_number=shop.number,
                task=HOLD_TASK,
                on_behalf_of="Dana Reyes",
                call_reason="to ask about opening hours",
            )
            report.evidence["early_call"] = early
            report.check(
                "A call before the phone check is refused, and the refusal "
                "names the phone check",
                "call_id" not in early
                and "start_caller_id_verification" in str(early.get("refused")),
                str(early.get("refused"))[:150],
            )

            # --- The phone check. The assistant waits for "done" ---------------
            started, view, reads = await check_by_site(token, site, phone)
            await phone.hang_up()
            report.check(
                "The answer of the phone check tells the assistant that it "
                "must read the status after the code, and why",
                "must call get_account_status" in started.get("next_step", "")
                and "first conversation" in started.get("next_step", ""),
                started.get("next_step", "")[-200:],
            )

            # --- Omar's assistant never reads the status: it calls at once ------
            # (The assistant on the live service did this.)
            await shop.answer_with_script(HOLD_SCRIPT)
            omar, omar_site, omar_org = await person(shop, "Claude")
            made.append(omar_org)
            _, omar_view, _ = await check_by_site(omar, omar_site, shop)
            ask = dict(
                phone_number=phone.number,
                task=HOLD_TASK,
                on_behalf_of="Omar Haddad",
                call_reason="to ask about opening hours",
            )
            await phone.answer_with_script(HOLD_SCRIPT)
            first_call = await tool(mcp_url, omar, "place_call", **ask)
            note = first_call.get("first_call_note", "")
            await asyncio.sleep(8)
            if "call_id" in first_call:
                await tool(mcp_url, omar, "end_call", call_id=first_call["call_id"])
            omar_status = await tool(mcp_url, omar, "get_account_status")
            await asyncio.sleep(4)
            second_call = await tool(mcp_url, omar, "place_call", **ask)
            if "call_id" in second_call:
                await tool(mcp_url, omar, "end_call", call_id=second_call["call_id"])
            await phone.hang_up()
            report.evidence["first_call_of_assistant_with_no_status_read"] = first_call
            report.check(
                "An assistant that never reads the status and calls at once "
                "gets the call, and with it the other first-conversation "
                "steps (what the service does, contacts). They come one "
                "time: not in the status after, and not with the next call",
                omar_view.get("caller_id") == shop.number
                and "call_id" in first_call
                and 0 <= note.find("what more") < note.find("phone contacts")
                and "DanaDial does not read or keep contacts" in note
                and omar_status["setup"]["state"] == "ready"
                and "call_id" in second_call
                and "first_call_note" not in second_call,
                f"first call {first_call.get('call_id')}: {note[:90]!r}; status "
                f"after: {omar_status['setup']['state']!r}; second call has "
                f"the note: {'first_call_note' in second_call}",
            )

            # --- Dana says "done": the assistant reads the status --------------
            status = await assistant("get_account_status")
            report.evidence["first_status_of_assistant"] = status.get("setup")
            welcome = status["setup"]["next_step"]
            places = [
                welcome.find(w)
                for w in ("what DanaDial does", "test call", "phone contacts")
            ]
            report.check(
                f"The web site read the account {reads} times after the "
                "check started, and completed the check. The assistant still "
                "gets the steps of the first conversation, in sequence",
                view.get("caller_id") == phone.number
                and status["setup"]["state"] == "welcome"
                and status["caller_id"] == phone.number
                and status["can_call"] is True
                and 0 <= places[0] < places[1] < places[2],
                f"web site: caller ID {view.get('caller_id')}; assistant: state "
                f"{status['setup']['state']!r}: {welcome[:110]}",
            )
            again = await assistant("get_account_status")
            site_after = await site_account()
            report.check(
                "The steps are given one time: the next read of the assistant "
                "and the web site show only that the setup is complete",
                again["setup"]["state"] == "ready"
                and site_after["setup"]["state"] == "ready",
                f"assistant: {again['setup']['state']!r}; web site: "
                f"{site_after['setup']['state']!r}",
            )

            # --- The call that she asked for goes out now -----------------------
            await shop.answer_with_script(HOLD_SCRIPT)
            call = await assistant(
                "place_call",
                phone_number=shop.number,
                task=HOLD_TASK,
                on_behalf_of="Dana Reyes",
                call_reason="to ask about opening hours",
            )
            result: dict = {}
            began = time.time()
            while "call_id" in call and time.time() < began + 60:
                await asyncio.sleep(5)
                result = await assistant("get_call_result", call_id=call["call_id"])
                if result.get("status") == "in_progress" and "Bright Bikes" in str(
                    result.get("transcript")
                ):
                    break
            ended = (
                await assistant("end_call", call_id=call["call_id"])
                if "call_id" in call
                else {}
            )
            report.check(
                "The call that she asked for goes out after the check, shows "
                "her number, and reaches the shop",
                call.get("from") == phone.number
                and "Bright Bikes" in str(result.get("transcript"))
                and ended.get("ended_now") is True,
                f"call {call.get('call_id')}: from {call.get('from')}; "
                f"{str(result.get('transcript'))[:110]!r}",
            )
        finally:
            await phone.hang_up()
            await shop.hang_up()
            await op("phone-identities/release", **me)
            await op("phone-identities/release", phone_number=shop.number)
            for made_id in made:
                closed = await op(f"accounts/{made_id}/close")
                print(f"closed account {made_id}: HTTP {closed.status_code}")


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
    lines = ["# First conversation check", "", f"Service: `{args.base_url}`", ""]
    lines += [
        f"- **{'PASS' if c['passed'] else 'FAIL'}** {c['name']}  \n  {c['detail']}"
        for c in report.checks
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
