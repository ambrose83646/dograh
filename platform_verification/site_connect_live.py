"""The real /connect routes of danadial.com with the live service.

One person signs in on the web site with the test phone, and connects an
assistant. The assistant must read the same account as the web site.
Works with the setting on or off: the consent step is valid in both cases.

Needs PLATFORM_TWILIO_ACCOUNT_SID, PLATFORM_TWILIO_AUTH_TOKEN (to read the
text message of the test phone) and OPERATOR_TOKEN. The web site sends one
code each minute for a phone, so wait one minute between runs.
"""

import asyncio, json, os, re, secrets, sys
from urllib.parse import parse_qs, urlsplit
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from oauth_sign_in import Host, pkce, tool
from verify import TestPhone

BASE, SITE, PHONE = "https://app.danadial.com", "https://danadial.com", "+12088972452"
CALLBACK = "cursor://anysphere.cursor-mcp/oauth/callback"
NAME = "Connect check <b>"
ok = True


def check(name, passed, detail=""):
    global ok
    ok = ok and bool(passed)
    print(f"[{'PASS' if passed else 'FAIL'}] {name} — {detail}")


async def main():
    phone = TestPhone(
        PHONE,
        os.environ["PLATFORM_TWILIO_ACCOUNT_SID"],
        os.environ["PLATFORM_TWILIO_AUTH_TOKEN"],
    )
    async with (
        httpx.AsyncClient(timeout=30, follow_redirects=False) as http,
        httpx.AsyncClient(base_url=SITE, timeout=30) as site,
    ):
        server = (
            await http.get(BASE + "/.well-known/oauth-authorization-server")
        ).json()
        host = Host(http, server, CALLBACK)
        (await host.register(NAME)).raise_for_status()

        async def begin():
            verifier, challenge = pkce()
            state = secrets.token_urlsafe(8)
            first = await host.start(challenge, state)
            url = first.headers["location"]
            return {
                "verifier": verifier,
                "state": state,
                "url": url,
                "id": parse_qs(urlsplit(url).query)["request"][0],
            }

        step = await begin()
        hop = await http.get(step["url"])
        print(
            f"consent address on live: HTTP {hop.status_code} -> {hop.headers.get('location', '(own page)')[:50]}"
        )

        no_sign_in = await http.post(
            BASE + "/oauth/consent", data={"request": step["id"], "decision": "allow"}
        )
        if hop.status_code == 303:
            check(
                'The live service sends the browser to the page of the web site, and "Allow" with no sign-in gives no code',
                hop.headers.get("location") == f"{SITE}/connect?request={step['id']}"
                and no_sign_in.status_code == 303
                and no_sign_in.headers.get("location") == hop.headers.get("location"),
                f'"Allow" with no sign-in: HTTP {no_sign_in.status_code} to {no_sign_in.headers.get("location", "")[:40]}',
            )
        else:
            step = await begin()  # the old page used the step
        anon = await site.post(f"/api/connect/{step['id']}", json={"decision": "allow"})
        seen = set(await phone.texts())
        start = await site.post("/api/auth/start", json={"phoneNumber": PHONE})
        print("start:", start.status_code, start.text[:160])
        codes = await phone.new_codes(seen, wait=75)
        verify = await site.post(
            "/api/auth/verify", json={"phoneNumber": PHONE, "code": codes[0]}
        )
        check(
            "A request with no sign-in is refused, then the sign-in on the web site works",
            anon.status_code == 401 and verify.status_code == 200,
            f"no sign-in {anon.status_code}; start {start.status_code}; verify {verify.status_code}",
        )

        details = await site.get(f"/api/connect/{step['id']}")
        d = (
            details.json()
            if details.headers.get("content-type", "").startswith("application/json")
            else {}
        )
        print("details keys:", sorted(d))
        flat = json.dumps(d)
        check(
            "The web site gets the name of the assistant and where the browser goes after",
            details.status_code == 200
            and NAME in flat.replace("\\u003c", "<").replace("\\u003e", ">")
            and "anysphere.cursor-mcp" in flat,
            f"HTTP {details.status_code}: {details.text[:200]}",
        )

        by_get = await site.get(f"/api/connect/{step['id']}?decision=allow")
        still = await site.get(f"/api/connect/{step['id']}")
        check(
            "A GET does not use the consent step",
            still.status_code == 200
            and "redirect" not in by_get.text.lower()[:400].replace("returns", ""),
            f"GET with decision {by_get.status_code}; step after {still.status_code}",
        )

        cross = await site.post(
            f"/api/connect/{step['id']}",
            json={"decision": "allow"},
            headers={
                "Origin": "https://evil.example",
                "Referer": "https://evil.example/x",
            },
        )
        bare = await site.post(f"/api/connect/{step['id']}", json={"decision": "allow"})
        check(
            "A decision that does not come from the page of the web site is refused, and the step stays valid",
            cross.status_code == 403
            and bare.status_code == 403
            and (await site.get(f"/api/connect/{step['id']}")).status_code == 200,
            f"other site {cross.status_code}; no origin {bare.status_code}",
        )
        site.headers.update(
            {
                "Origin": SITE,
                "Referer": f"{SITE}/connect?request={step['id']}",
                "Sec-Fetch-Site": "same-origin",
                "X-DanaDial-Consent": "1",
            }
        )
        op = {"X-Operator-Token": os.environ["OPERATOR_TOKEN"]}

        async def oauth_accounts():
            r = await http.get(
                BASE + "/api/v1/platform/operator/oauth/summary", headers=op
            )
            r.raise_for_status()
            return set(r.json()["organization_ids"])

        before = await oauth_accounts()
        allowed = await site.post(
            f"/api/connect/{step['id']}", json={"decision": "allow"}
        )
        a = allowed.json() if allowed.status_code == 200 else {}
        print("allow keys:", sorted(a))
        where = next(
            (v for v in a.values() if isinstance(v, str) and v.startswith(CALLBACK)), ""
        )
        q = parse_qs(urlsplit(where).query)
        tokens = await host.token(
            grant_type="authorization_code",
            code=q.get("code", [""])[0],
            redirect_uri=CALLBACK,
            code_verifier=step["verifier"],
        )
        t = tokens.json() if tokens.status_code == 200 else {}
        check(
            '"Allow" gives the address of the host with the code and the state, and the code gives tokens',
            allowed.status_code == 200
            and q.get("state") == [step["state"]]
            and tokens.status_code == 200,
            f"HTTP {allowed.status_code} to {where[:44]}; tokens HTTP {tokens.status_code}; body {'' if where else allowed.text[:200]}",
        )

        status = await tool(
            BASE + "/mcp", t.get("access_token", "x"), "get_account_status"
        )
        account = await site.get("/api/account")
        acc = account.json() if account.status_code == 200 else {}
        print("site account keys:", sorted(acc)[:30])
        print("assistant status keys:", sorted(status)[:30])
        pairs = {
            "caller_id": "callerId",
            "plan": "plan",
            "minutes_total": "minutesTotal",
            "minutes_used": "minutesUsed",
            "calls_in_last_24_hours": "callsInLast24Hours",
            "outbound_calls_from": "outboundCallsFrom",
        }
        same = {k: (status.get(k), acc.get(v)) for k, v in pairs.items()}
        shown = {
            k: tuple(
                str(x)[-4:] if k in ("caller_id", "outbound_calls_from") and x else x
                for x in v
            )
            for k, v in same.items()
        }
        check(
            "The assistant reads the same account as the web site",
            "refused" not in status
            and "minutes_total" in status
            and "minutesTotal" in acc
            and all(x == y for x, y in same.values()),
            f"(assistant, web site): {shown}; setup {status.get('setup', {}).get('state')}",
        )

        after = await oauth_accounts()
        check(
            "The connection made no new account with no phone on live",
            after == before,
            f"accounts from an assistant sign-in: {len(before)} before, {len(after)} after",
        )

        again = await site.post(
            f"/api/connect/{step['id']}", json={"decision": "allow"}
        )
        check(
            "The consent step works one time",
            again.status_code in (404, 410, 400) and CALLBACK not in again.text,
            f"second use HTTP {again.status_code}: {again.text[:120]}",
        )

        c = await begin()
        cancelled = await site.post(
            f"/api/connect/{c['id']}", json={"decision": "cancel"}
        )
        cw = next(
            (
                v
                for v in (
                    cancelled.json() if cancelled.status_code == 200 else {}
                ).values()
                if isinstance(v, str) and v.startswith(CALLBACK)
            ),
            "",
        )
        cq = parse_qs(urlsplit(cw).query)
        check(
            '"Cancel" tells the host and gives no code',
            cq.get("error") == ["access_denied"]
            and "code" not in cq
            and cq.get("state") == [c["state"]],
            f"HTTP {cancelled.status_code}: {cw[:90]}",
        )

        if t.get("refresh_token") and server.get("revocation_endpoint"):
            r = await http.post(
                server["revocation_endpoint"],
                data={"token": t["refresh_token"], "client_id": host.client_id},
            )
            print(f"revoked the test tokens: HTTP {r.status_code}")
        out = await site.post("/api/auth/logout")
        print(f"signed out of the web site: HTTP {out.status_code}")
    print("RESULT", "PASS" if ok else "FAIL")


try:
    asyncio.run(main())
except Exception as exc:  # noqa: BLE001
    print("[FAIL] The run finished without an unexpected error —", repr(exc)[:400])
    print("RESULT FAIL")
