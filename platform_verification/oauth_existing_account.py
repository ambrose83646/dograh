"""A person must sign in to connect an assistant, and gets their own account.

The run does what a person, the web site and a plugin host do. Maria has a
DanaDial account from the web site (phone sign-in) with a paid plan. She adds
DanaDial to an assistant. The service sends her browser to the web site. The
web site knows her session, shows its own "Allow" page, and tells the service
her decision with her session token. The run plays the web site: it makes the
two requests that the server of the web site makes. It makes no phone calls.

The service must run with PLATFORM_ACCOUNT_CONSENT_URL set to the address in
``--site-url``.

How this can fail (written before the code):

 1. The consent address still shows the page that makes a new account, so a
    person never gets to the sign-in of the web site.
 2. A person who is not signed in sends "Allow" to the service directly and
    gets an empty account. A person with a verified caller ID then has an
    assistant that cannot call.
 3. The web site cannot show which assistant asks, or the request for that
    uses the consent step.
 4. A request with no session, with a session that was signed out, or with
    the token of an assistant, connects an assistant to an account.
 5. A refused request uses the consent step, so the person cannot continue.
 6. "Allow" makes one more empty account, or the assistant reads an account
    that is not Maria's: no plan.
 7. The code goes to a different address than the callback of the host, or
    the state of the host is lost.
 8. The consent step works two times: a second assistant gets Maria's account
    with no action of Maria.
 9. "Cancel" on the web site gives tokens, or does not tell the host.
10. Maria signs out of the web site and her assistant stops.
11. A new person cannot connect: the sign-in of the web site makes their
    account, but the assistant does not get it.
12. The owner of a closed account connects an assistant to it.
13. The token of an assistant connects one more assistant to the account.
"""

import argparse
import asyncio
import json
import os
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from oauth_sign_in import Host, connects, pkce, tool
from verify import Report, TestPhone

CALLBACK = "cursor://anysphere.cursor-mcp/oauth/callback"
PLAN = "Existing account check plan"
NAME = "Grok Bot <b>"


async def run(args, report: Report) -> None:
    base = args.base_url.rstrip("/")
    mcp_url = base + "/mcp"
    local = (args.operator_url or base).rstrip("/")
    site = args.site_url
    operator = {"X-Operator-Token": args.operator_token}
    phone = TestPhone(args.test_phone, args.twilio_account_sid, args.twilio_auth_token)
    me = {"phone_number": phone.number}
    made: list[int] = []

    async with (
        httpx.AsyncClient(timeout=30, follow_redirects=False) as http,
        httpx.AsyncClient(base_url=local, timeout=60) as api,
    ):

        async def op(method: str, path: str, **json_body) -> httpx.Response:
            return await api.request(
                method,
                "/api/v1/platform/operator/" + path,
                headers=operator,
                json=json_body or None,
            )

        async def oauth_organizations() -> set[int]:
            return set((await op("GET", "oauth/summary")).json()["organization_ids"])

        async def begin(host: Host) -> dict:
            """The host sends a person to the consent address."""
            verifier, challenge = pkce()
            state = secrets.token_urlsafe(8)
            first = await host.start(challenge, state)
            consent_url = first.headers["location"]
            return {
                "verifier": verifier,
                "state": state,
                "consent_url": consent_url,
                "request": parse_qs(urlsplit(consent_url).query)["request"][0],
            }

        def consent_api(step: dict) -> str:
            return "/api/v1/platform/oauth/consent/" + step["request"]

        async def tokens_for(host: Host, step: dict, where: str) -> httpx.Response:
            query = parse_qs(urlsplit(where).query)
            return await host.token(
                grant_type="authorization_code",
                code=query.get("code", [""])[0],
                redirect_uri=host.callback,
                code_verifier=step["verifier"],
            )

        try:
            (await op("POST", "oauth/reset-limits")).raise_for_status()
            (await op("POST", "phone-identities/release", **me)).raise_for_status()
            await op("POST", "phone-identities/reset-code-limit", **me)

            # --- Maria has an account from the web site, with a plan ---------
            seen = set(await phone.texts())
            await api.post("/api/v1/platform/auth/start", json=me)
            codes = await phone.new_codes(seen)
            signed_in = await api.post(
                "/api/v1/platform/auth/verify", json={**me, "code": codes[0]}
            )
            signed_in.raise_for_status()
            maria_auth = {"Authorization": f"Bearer {signed_in.json()['token']}"}
            maria_org = signed_in.json()["user"]["organization_id"]
            made.append(maria_org)
            now = datetime.now(UTC)
            (
                await op(
                    "PUT",
                    f"accounts/{maria_org}/plan",
                    name=PLAN,
                    included_seconds=3000,
                    period_start=(now - timedelta(days=1)).isoformat(),
                    period_end=(now + timedelta(days=29)).isoformat(),
                )
            ).raise_for_status()
            maria_view = (
                await api.get("/api/v1/platform/account", headers=maria_auth)
            ).json()

            server = (
                await http.get(base + "/.well-known/oauth-authorization-server")
            ).json()
            host = Host(http, server, CALLBACK)
            (await host.register(NAME)).raise_for_status()

            # --- The browser goes to the web site first ----------------------
            step = await begin(host)
            hop = await http.get(step["consent_url"])
            before = await oauth_organizations()
            no_sign_in = await http.post(
                base + "/oauth/consent",
                data={"request": step["request"], "decision": "allow"},
            )
            to_site = f"{site}?request={step['request']}"
            report.check(
                "The consent address sends the browser to the sign-in page of "
                'the web site, with the consent step. "Allow" with no sign-in '
                "gives no code and makes no account: it goes to the same page",
                hop.status_code == 303
                and hop.headers.get("location") == to_site
                and no_sign_in.status_code == 303
                and no_sign_in.headers.get("location") == to_site
                and await oauth_organizations() == before,
                f"page: HTTP {hop.status_code} to {hop.headers.get('location', '')[:44]}; "
                f'"Allow" with no sign-in: HTTP {no_sign_in.status_code} to '
                f"{no_sign_in.headers.get('location', '')[:44]}",
            )

            # --- The web site asks which assistant this is --------------------
            details = await api.get(consent_api(step), headers=maria_auth)
            details_again = await api.get(consent_api(step), headers=maria_auth)
            report.check(
                "The web site gets the name of the assistant and where the "
                "browser goes after, and can ask two times",
                details.status_code == 200
                and details.json() == details_again.json()
                and details.json()["client_name"] == NAME
                and details.json()["returns_to"] == urlsplit(CALLBACK).netloc,
                f"HTTP {details.status_code}: {details.text[:160]}",
            )

            # --- Requests that must not connect an assistant ------------------
            allow = {"decision": "allow"}
            no_session = await api.post(consent_api(step), json=allow)
            made_up = await api.post(
                consent_api(step), json=allow,
                headers={"Authorization": "Bearer " + secrets.token_urlsafe(40)},
            )  # fmt: skip
            still = await api.get(consent_api(step), headers=maria_auth)
            report.check(
                "A request with no session or with a made-up session is "
                "refused, and the consent step stays valid for Maria",
                [no_session.status_code, made_up.status_code] == [401, 401]
                and still.status_code == 200,
                f"no session {no_session.status_code}, made-up "
                f"{made_up.status_code}; "
                f"step after: HTTP {still.status_code}",
            )

            # --- Maria selects "Allow" on the web site ------------------------
            before = await oauth_organizations()
            allowed = await api.post(consent_api(step), json=allow, headers=maria_auth)
            where = allowed.json().get("redirect_to", "")
            back = parse_qs(urlsplit(where).query)
            granted = await tokens_for(host, step, where)
            token = granted.json().get("access_token", "")
            seen_by_assistant = await tool(mcp_url, token, "get_account_status")
            after = await oauth_organizations()
            report.check(
                '"Allow" of a signed-in person sends the code to the callback '
                "of the host with its state, and makes no new account",
                allowed.status_code == 200
                and where.startswith(CALLBACK + "?")
                and back.get("state") == [step["state"]]
                and granted.status_code == 200
                and after == before,
                f"HTTP {allowed.status_code} to {where[:44]}; tokens HTTP "
                f"{granted.status_code}; new accounts: {sorted(after - before)}",
            )
            report.check(
                "The assistant reads Maria's account: her plan and her minutes",
                seen_by_assistant.get("plan") == PLAN
                and seen_by_assistant.get("minutes_total")
                == maria_view["minutes_total"]
                and maria_view["plan"] == PLAN,
                f"assistant: plan {seen_by_assistant.get('plan')!r}, "
                f"{seen_by_assistant.get('minutes_total')} minutes; web site: plan "
                f"{maria_view['plan']!r}, {maria_view['minutes_total']} minutes",
            )

            # --- The assistant cannot give Maria's account to others ----------
            other_step = await begin(host)
            by_assistant = await api.post(
                consent_api(other_step), json=allow,
                headers={"Authorization": f"Bearer {token}"},
            )  # fmt: skip
            report.check(
                "The token of Maria's assistant cannot connect one more "
                "assistant to her account",
                bool(token) and by_assistant.status_code == 401,
                f"HTTP {by_assistant.status_code}",
            )

            # --- The step is used ---------------------------------------------
            second = await api.post(consent_api(step), json=allow, headers=maria_auth)
            page_after = await http.get(step["consent_url"])
            form_after = await http.post(
                base + "/oauth/consent",
                data={"request": step["request"], "decision": "allow"},
            )
            code_again = await tokens_for(host, step, where)
            report.check(
                "A consent step that Maria used cannot be used again, by the "
                "web site or by the page of the service, and its code works "
                "one time",
                second.status_code == 404
                and page_after.status_code == 400
                and form_after.status_code == 400
                and "location" not in form_after.headers
                and code_again.json().get("error") == "invalid_grant",
                f"web site again {second.status_code}; page {page_after.status_code}; "
                f"form {form_after.status_code}; code again {code_again.status_code}",
            )

            # --- "Cancel" on the web site ---------------------------------------
            cancel_step = await begin(host)
            cancelled = await api.post(
                consent_api(cancel_step), json={"decision": "cancel"},
                headers=maria_auth,
            )  # fmt: skip
            cancel_where = cancelled.json().get("redirect_to", "")
            cancel_query = parse_qs(urlsplit(cancel_where).query)
            cancel_tokens = await tokens_for(host, cancel_step, cancel_where)
            report.check(
                '"Cancel" on the web site tells the host and gives no tokens',
                cancelled.status_code == 200
                and cancel_query.get("error") == ["access_denied"]
                and cancel_query.get("state") == [cancel_step["state"]]
                and "code" not in cancel_query
                and cancel_tokens.status_code != 200
                and "access_token" not in cancel_tokens.text,
                f"HTTP {cancelled.status_code}: {cancel_where[:80]}; tokens HTTP "
                f"{cancel_tokens.status_code}",
            )

            # --- Maria signs out of the web site --------------------------------
            pending = await begin(host)
            signed_out = await api.post(
                "/api/v1/platform/auth/logout", headers=maria_auth
            )
            late = await api.post(consent_api(pending), json=allow, headers=maria_auth)
            report.check(
                "After Maria signs out of the web site, her session cannot "
                "connect an assistant, and the assistant that she connected "
                "still works",
                signed_out.status_code == 204
                and late.status_code == 401
                and await connects(mcp_url, token),
                f"sign-out {signed_out.status_code}; request after {late.status_code}",
            )

            # --- A closed account ----------------------------------------------
            seen = set(await phone.texts())
            await op("POST", "phone-identities/reset-code-limit", **me)
            await api.post("/api/v1/platform/auth/start", json=me)
            codes = await phone.new_codes(seen)
            again = await api.post(
                "/api/v1/platform/auth/verify", json={**me, "code": codes[0]}
            )
            maria_auth = {"Authorization": f"Bearer {again.json()['token']}"}
            same_account = again.json()["user"]["organization_id"] == maria_org
            (await op("POST", f"accounts/{maria_org}/close")).raise_for_status()
            closed_step = await begin(host)
            closed = await api.post(
                consent_api(closed_step), json=allow, headers=maria_auth
            )
            report.check(
                "The owner of a closed account cannot connect an assistant to it",
                same_account and closed.status_code == 403,
                f"same account after a new sign-in: {same_account}; HTTP "
                f"{closed.status_code}",
            )

            # --- A new person: the sign-in of the web site makes the account ---
            (await op("POST", "phone-identities/release", **me)).raise_for_status()
            await op("POST", "phone-identities/reset-code-limit", **me)
            seen = set(await phone.texts())
            await api.post("/api/v1/platform/auth/start", json=me)
            codes = await phone.new_codes(seen)
            newcomer = await api.post(
                "/api/v1/platform/auth/verify", json={**me, "code": codes[0]}
            )
            new_auth = {"Authorization": f"Bearer {newcomer.json()['token']}"}
            new_org = newcomer.json()["user"]["organization_id"]
            made.append(new_org)
            before = await oauth_organizations()
            new_step = await begin(host)
            new_allowed = await api.post(
                consent_api(new_step), json=allow, headers=new_auth
            )
            new_tokens = await tokens_for(
                host, new_step, new_allowed.json().get("redirect_to", "")
            )
            new_token = new_tokens.json().get("access_token", "")
            new_status = await tool(mcp_url, new_token, "get_account_status")
            new_view = (
                await api.get("/api/v1/platform/account", headers=new_auth)
            ).json()
            report.check(
                "A new person signs in on the web site and gets one account: "
                "the assistant and the web site read the same account, which "
                "is not Maria's, and no account with no phone is made",
                new_org != maria_org
                and new_allowed.status_code == 200
                and new_view["organization_id"] == new_org
                and new_status.get("plan") != PLAN
                and new_status.get("minutes_total") == new_view["minutes_total"]
                and await oauth_organizations() == before,
                f"account {new_org} (Maria's was {maria_org}); assistant: plan "
                f"{new_status.get('plan')!r}, {new_status.get('minutes_total')} "
                f"minutes, setup {new_status.get('setup', {}).get('state')}",
            )
            report.evidence.update(maria=maria_org, newcomer=new_org)
        finally:
            await op("POST", "oauth/reset-limits")
            await op("POST", "phone-identities/release", **me)
            for organization_id in made:
                closed = await op("POST", f"accounts/{organization_id}/close")
                print(f"closed account {organization_id}: HTTP {closed.status_code}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--operator-url", default="")
    parser.add_argument("--operator-token", required=True)
    parser.add_argument("--test-phone", required=True)
    parser.add_argument("--site-url", required=True)
    parser.add_argument(
        "--twilio-account-sid", default=os.getenv("PLATFORM_TWILIO_ACCOUNT_SID", "")
    )
    parser.add_argument(
        "--twilio-auth-token", default=os.getenv("PLATFORM_TWILIO_AUTH_TOKEN", "")
    )
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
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
    lines = ["# Existing account consent check", "", f"Service: `{args.base_url}`", ""]
    lines += [
        f"- **{'PASS' if c['passed'] else 'FAIL'}** {c['name']}  \n  {c['detail']}"
        for c in report.checks
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
