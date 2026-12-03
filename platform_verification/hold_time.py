"""Hold time does not use the account's minutes; all other time does.

Lena adds DanaDial in her assistant and makes real calls to a test phone.
The test phone plays a shop: a queue with hold music, a queue with repeated
messages, an employee who goes quiet and later asks her to hold, and a phone
menu that connects slowly. The last call is made with fewer minutes left
than the hold is long.

The test phone's script gives the true hold time: pauses and music have an
exact length, and the length of spoken words is estimated from the number of
words. The run compares that with the hold time that the service recorded.

How this can fail (written before the code):

 1. A hold is not found. The queue plays only music after one message, so
    the agent hears no more words, and the minutes continue to count.
 2. The first hold message comes while the service still decides what
    answered the call, and the hold starts late or not at all.
 3. The hold does not end when a person answers. The conversation after the
    hold is free.
 4. A hold message that plays again ends the hold, and only a part of the
    hold is recorded.
 5. Silence in a conversation is recorded as a hold: an employee goes quiet
    with no word about a hold.
 6. A phone menu, or the wait while a menu connects the call, is recorded as
    a hold.
 7. A person asks the agent to hold, and that is not recorded, because only
    recordings count.
 8. The record is wrong: the time that counts plus the hold time is not the
    length of the call, a period is outside the call, or periods overlap.
 9. The account's minutes do not agree with the calls: the account status
    counts the full length of the calls.
10. The call is cut during a hold when the minutes that were left are over,
    as before this change.
11. The minutes do not start to count again after the hold: a call with few
    minutes left is not cut in the conversation after the hold.

With ``--quiet`` the run tests a person who is slow to speak after the agent
says who it is. No call in it has a hold.

15. A person who is quiet for about 7 seconds gets no question and no end
    of the call: the agent waits and then gets the answer.
16. A person who is quiet for about 14 seconds gets one question, and the
    call goes on when the person answers.
17. A line with no sound at all is not kept open: the call ends.

With ``--limits`` the run tests the two limits for the length of a call. The
service must then run with short limits (``PLATFORM_MAX_CALL_SECONDS`` and
``PLATFORM_MAX_CALL_SECONDS_WITH_HOLD``); the run reads them from the
account status.

12. A call with a hold is cut at the limit for a call without a hold.
13. A hold that does not end keeps the line open: the call is not cut at the
    limit for a call with a hold.
14. The limit for a call without a hold is gone: a call with no hold runs
    until the longer limit.
"""

import argparse
import asyncio
import json
import re
import os
import sys
import time
import urllib.parse
from pathlib import Path

import asyncpg
import httpx

sys.path.insert(0, str(Path(__file__).parent))
from oauth_sign_in import Host, tool
from verify import Report, TestPhone

CALLBACK = "cursor://anysphere.cursor-mcp/oauth/callback"
LIVE = ("ringing", "in_progress")
MUSIC = "http://com.twilio.music.classical.s3.amazonaws.com/ClockworkWaltz.mp3"
MUSIC_SECONDS = 190.7
# Twilio's default voice, measured on these scripts.
WORDS_PER_SECOND = 2.7
TASK = (
    "Call Bright Bikes and ask if the shop is open on Saturday, and at what "
    "times. If you are put on hold, wait on the line until a person answers."
)
FIRST = (
    "Thank you for calling Bright Bikes. All of our staff are with other "
    "customers. Please stay on the line."
)
AGAIN = "Your call is important to us. Please stay on the line."
SAM = "Hello, Bright Bikes, this is Sam. How can I help you?"
OPEN = "Yes, we are open on Saturday, from nine to five. Goodbye."


def echo(body: str) -> str:
    return "https://twimlets.com/echo?Twiml=" + urllib.parse.quote(
        f"<Response>{body}</Response>", safe=""
    )


def say(words: str) -> str:
    return f"<Say>{words}</Say>"


def pause(seconds: int) -> str:
    return f'<Pause length="{seconds}"/>'


def spoken(words: str) -> float:
    return len(words.split()) / WORDS_PER_SECOND


def listen(seconds: int, then: str) -> str:
    """The test phone listens until 3 seconds with no sound, then goes on."""
    return (
        f'<Record playBeep="false" timeout="3" maxLength="{seconds}" '
        f'method="GET" action="{then.replace("&", "&amp;")}"/>'
    )


def answer_and_end() -> str:
    return listen(25, echo(say(OPEN) + pause(8)))


def music_queue() -> tuple[str, float]:
    """One message, then music with no words, one more message, a person."""
    script = (
        say(FIRST)
        + f"<Play>{MUSIC}</Play>"
        + say(AGAIN)
        + pause(20)
        + say(SAM)
        + answer_and_end()
    )
    return script, MUSIC_SECONDS + spoken(AGAIN) + 20


def message_queue(times: int) -> tuple[str, float]:
    """A message each 20 seconds, then a person."""
    script = say(FIRST) + (pause(20) + say(AGAIN)) * times + pause(3) + say(SAM)
    return script + answer_and_end(), times * (20 + spoken(AGAIN)) + 3


# Shorter than the time after which the service asks "are you there?".
QUIET = 8
ASKED_HOLD = 40
SORRY = (
    "Sorry, I was with a customer. Yes, we are open on Saturday, from nine "
    "to five. Can you hold for a moment, please? I will be right back."
)
BACK = "Thank you for holding. Is there anything else?"


def quiet_then_hold() -> str:
    """An employee goes quiet, answers, and then asks the caller to hold."""
    end = echo(say("Thank you. Goodbye.") + pause(8))
    middle = echo(
        say("Yes.")
        + pause(QUIET)
        + say(SORRY)
        + pause(ASKED_HOLD)
        + say(BACK)
        + listen(20, end)
    )
    return say("Hello, Bright Bikes.") + listen(25, middle)


CONNECT_WAIT = 20


async def run(args, report: Report) -> None:
    base = args.base_url.rstrip("/")
    mcp_url = base + "/mcp"
    operator = {"X-Operator-Token": args.operator_token}
    phone = TestPhone(args.test_phone, args.twilio_account_sid, args.twilio_auth_token)
    shop = TestPhone(args.shop_phone, args.twilio_account_sid, args.twilio_auth_token)
    me = {"phone_number": phone.number}
    made: list[int] = []
    # Without a database (a live service), the usage comes from the call record.
    database = (
        await asyncpg.connect(args.database_url.replace("+asyncpg", ""))
        if args.database_url
        else None
    )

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
            (await op("POST", "oauth/reset-limits")).raise_for_status()
            (await op("POST", "phone-identities/release", **me)).raise_for_status()
            server = (
                await http.get(base + "/.well-known/oauth-authorization-server")
            ).json()
            host = Host(http, server, CALLBACK)
            (await host.register("Grok Bot")).raise_for_status()
            before = set((await op("GET", "oauth/summary")).json()["organization_ids"])
            lena = (await host.authorize())["access_token"]

            async def lena_tool(name: str, **arguments) -> dict:
                return await tool(mcp_url, lena, name, **arguments)

            await lena_tool("get_account_status")
            (organization_id,) = (
                set((await op("GET", "oauth/summary")).json()["organization_ids"])
                - before
            )
            made.append(organization_id)
            # The run needs more than the 10 free minutes.
            allowance = f"accounts/{organization_id}/allowance"
            (await op("PUT", allowance, free_seconds=3600)).raise_for_status()

            await phone.answer_with_code("000000")
            started = await lena_tool("start_caller_id_verification", **me)
            await phone.answer_with_code(started["validation_code"])
            for _ in range(14):
                await asyncio.sleep(5)
                if (await lena_tool("get_account_status"))["setup"]["done"]:
                    break
            await phone.hang_up()

            calls: list[dict] = []

            async def call(name: str, prepare, wait: int = 420) -> dict:
                await prepare
                placed = await lena_tool(
                    "place_call",
                    phone_number=shop.number,
                    task=TASK,
                    on_behalf_of="Lena Fischer",
                    call_reason="to ask about opening hours",
                )
                if "call_id" not in placed:
                    raise RuntimeError(f"place_call: {placed}")
                record: dict = {}
                until = time.time() + wait
                ended = time.time()
                while time.time() < until:
                    await asyncio.sleep(5)
                    record = await lena_tool(
                        "get_call_result", call_id=placed["call_id"]
                    )
                    if (
                        record["status"] not in LIVE
                        and record.get("transcript")
                        and (record.get("result") or time.time() > ended + 40)
                    ):
                        break
                    if record["status"] in LIVE:
                        ended = time.time()
                if database is None:
                    usage = {
                        "call_duration_seconds": record["duration_seconds"],
                        "billable_seconds": record.get(
                            "billed_seconds", record["duration_seconds"]
                        ),
                        "hold_seconds_excluded": record.get("hold_seconds_not_billed"),
                        "hold_periods": record.get("hold_periods"),
                    }
                else:
                    usage = json.loads(
                        await database.fetchval(
                            "SELECT usage_info::text FROM workflow_runs WHERE id = $1",
                            placed["call_id"],
                        )
                        or "{}"
                    )
                record["usage_record"] = {
                    key: usage.get(key)
                    for key in (
                        "call_duration_seconds",
                        "billable_seconds",
                        "hold_seconds_excluded",
                        "hold_periods",
                    )
                }
                report.evidence[name] = record
                calls.append(record)
                return record

            def held(record: dict) -> int:
                return int(record.get("hold_seconds_not_billed") or 0)

            def got_answer(record: dict) -> bool:
                text = json.dumps(record.get("result")).lower()
                return "nine" in text or "9" in text

            def describe(record: dict, true_hold: float | None = None) -> str:
                true = "" if true_hold is None else f"true hold {true_hold:.0f} s; "
                return (
                    f"{true}recorded hold {held(record)} s in "
                    f"{record.get('hold_periods') or []}; call "
                    f"{record.get('duration_seconds')} s, counted "
                    f"{record.get('billed_seconds', record.get('duration_seconds'))} s"
                )

            if args.quiet:

                def turns(record: dict) -> list[tuple[str, str]]:
                    return re.findall(
                        r"^\[[^\]]+\] (assistant|user): (.*)$",
                        record.get("transcript", ""),
                        re.M,
                    )

                def before_answer(record: dict) -> list[str]:
                    """What the agent said before the person gave the hours."""
                    said = []
                    for role, text in turns(record):
                        if role == "user" and "saturday" in text.lower():
                            return said
                        if role == "assistant":
                            said.append(text)
                    return []

                def person(quiet: int, words: str) -> str:
                    # The phone hears the agent to the end (3 seconds with no
                    # sound), and is then quiet for ``quiet`` seconds more.
                    return say("Hello?") + listen(
                        25, echo(pause(quiet) + say(words) + pause(20))
                    )

                answer = "Sorry, I was with a customer. Yes, we are open on Saturday, from nine to five."  # fmt: skip
                slow = await call("quiet_7_seconds_call",
                                  shop.answer_with_script(person(4, answer)))  # fmt: skip
                report.check(
                    "A person is quiet for about 7 seconds after the agent "
                    "says who it is: the agent says nothing more in that "
                    "time, and gets the answer",
                    len(before_answer(slow)) == 1 and got_answer(slow),
                    f"before the answer the agent said {before_answer(slow)}; "
                    f"call {slow.get('duration_seconds')} s; {slow.get('disposition')}",
                )
                slower = await call("quiet_14_seconds_call",
                                    shop.answer_with_script(person(11, answer)))  # fmt: skip
                report.check(
                    "A person is quiet for about 14 seconds: the agent asks "
                    "one time if the person is there, does not end the call, "
                    "and gets the answer",
                    len(before_answer(slower)) == 2 and got_answer(slower),
                    f"before the answer the agent said {before_answer(slower)}; "
                    f"call {slower.get('duration_seconds')} s; {slower.get('disposition')}",
                )
                dead = await call(
                    "no_sound_call",
                    shop.answer_with_script(say("Hello?") + pause(90)),
                    wait=150,
                )
                report.check(
                    "A line with no sound after the first word: the service "
                    "ends the call in less than 50 seconds",
                    15 <= dead["duration_seconds"] <= 50
                    and "idle" in str(dead.get("disposition")),
                    f"call {dead.get('duration_seconds')} s; {dead.get('disposition')}; "
                    f"agent said {[t for r, t in turns(dead) if r == 'assistant']}",
                )
                return

            if args.limits:
                status = await lena_tool("get_account_status")
                short = status["max_call_minutes"] * 60
                long = status["max_call_minutes_with_hold"] * 60
                report.evidence["limits_seconds"] = [short, long]
                if not (short <= 90 and short + 60 <= long <= 240):
                    raise RuntimeError(
                        f"the service must run with short limits, has {short}, {long}"
                    )
                script, true_hold = message_queue(5)
                through = await call("hold_past_short_limit_call",
                                     shop.answer_with_script(script))  # fmt: skip
                report.check(
                    f"With a limit of {short:.0f} seconds for a call, a call "
                    f"with a hold of about {true_hold:.0f} seconds is not cut: "
                    "the agent gets the answer from the person",
                    through["duration_seconds"] > true_hold + 15
                    and got_answer(through),
                    describe(through, true_hold),
                )
                endless = say(FIRST) + (pause(20) + say(AGAIN)) * 14
                stuck = await call("hold_with_no_end_call",
                                   shop.answer_with_script(endless))  # fmt: skip
                report.check(
                    "A hold that does not end: the service ends the call at "
                    f"the limit of {long:.0f} seconds for a call with a hold, "
                    "10 seconds more at most, and counts only the time "
                    "before the hold",
                    long - 3 <= stuck["duration_seconds"] <= long + 10
                    and stuck.get("disposition") == "call_duration_exceeded"
                    and stuck["usage_record"]["billable_seconds"] <= 15,
                    describe(stuck) + f"; {stuck.get('disposition')}",
                )
                talk = (
                    '<Say loop="20">We are open on Saturday from nine to five. '
                    "On all other days we are open from eight to six.</Say>"
                )
                plain = await call(
                    "no_hold_call",
                    shop.answer_with_script(
                        say("Hello, Bright Bikes.") + listen(20, echo(talk))
                    ),
                )
                report.check(
                    "A call with no hold: the service ends it at the limit of "
                    f"{short:.0f} seconds, 10 seconds more at most",
                    short - 3 <= plain["duration_seconds"] <= short + 10
                    and held(plain) == 0
                    and plain.get("disposition") == "call_duration_exceeded",
                    describe(plain) + f"; {plain.get('disposition')}",
                )
                return

            # --- 1. A queue with music --------------------------------------
            script, true_music = music_queue()
            music = await call("music_queue_call", shop.answer_with_script(script))
            report.check(
                "A queue that plays one message and then 3 minutes of music "
                "with no words: the recorded hold is the true hold, 15 seconds "
                "less at most and 5 seconds more at most",
                true_music - 15 <= held(music) <= true_music + 5,
                describe(music, true_music),
            )
            report.check(
                "After the music, the agent talks to the person and gets the answer",
                got_answer(music),
                str(music.get("result"))[:200],
            )

            # --- 2. A queue with a message each 20 seconds --------------------
            script, true_messages = message_queue(4)
            messages = await call("message_queue_call", shop.answer_with_script(script))
            report.check(
                "A queue that plays a message each 20 seconds: the messages "
                "do not end the hold. The recorded hold is the true hold, 15 "
                "seconds less at most and 5 seconds more at most, in one period",
                true_messages - 15 <= held(messages) <= true_messages + 5
                and len(messages.get("hold_periods") or []) == 1,
                describe(messages, true_messages),
            )

            # --- 3. Silence in a conversation, then a person asks to hold -----
            person = await call(
                "quiet_then_hold_call", shop.answer_with_script(quiet_then_hold())
            )
            periods = person.get("hold_periods") or []
            report.check(
                f"An employee is quiet for {QUIET} seconds with no word about "
                f"a hold, and later asks the agent to hold for {ASKED_HOLD} "
                "seconds: only the hold that was asked is recorded, as one "
                "period that starts after the quiet time",
                len(periods) == 1
                and ASKED_HOLD - 8 <= held(person) <= ASKED_HOLD + 4
                and periods[0]["from_second"] > QUIET + 12,
                describe(person, ASKED_HOLD),
            )

            # --- 4. A phone menu that connects slowly ---------------------------
            after = (
                say("Thank you. One moment, please, while we connect your call.")
                + pause(CONNECT_WAIT)
                + say("Hello, this is Sam at Bright Bikes.")
                + answer_and_end()
            )
            menu = await call(
                "menu_call",
                shop.answer_with_menu(
                    [
                        (
                            "Thank you for calling Bright Bikes. For the "
                            "service department, press 1. For opening hours "
                            "and all other questions, press 2.",
                            "2",
                            ["1"],
                        )
                    ],
                    after,
                ),
            )
            report.check(
                "A phone menu, and 20 seconds of silence while the menu "
                "connects the call, are not a hold: the full call counts",
                held(menu) == 0
                and menu.get("keys_pressed") == ["2"]
                and menu["usage_record"]["billable_seconds"]
                == menu["usage_record"]["call_duration_seconds"],
                describe(menu),
            )

            # --- The records --------------------------------------------------
            def consistent(record: dict) -> bool:
                usage = record["usage_record"]
                length = usage["call_duration_seconds"]
                held_seconds = usage.get("hold_seconds_excluded") or 0
                edges = [
                    (p["from_second"], p["from_second"] + p["seconds"])
                    for p in usage.get("hold_periods") or []
                ]
                return (
                    usage["billable_seconds"] + held_seconds == length
                    and held_seconds == sum(end - start for start, end in edges)
                    and all(0 <= start < end <= length + 1 for start, end in edges)
                    and all(a[1] <= b[0] for a, b in zip(edges, edges[1:]))
                )

            report.check(
                "In each record, the time that counts plus the hold time is "
                "the length of the call, and each hold period is in the call",
                all(consistent(c) for c in calls),
                "; ".join(str(c["usage_record"]) for c in calls)[:600],
            )
            status = await lena_tool("get_account_status")
            counted = sum(c["usage_record"]["billable_seconds"] for c in calls)
            full = sum(c["usage_record"]["call_duration_seconds"] for c in calls)
            report.evidence["account_status_after_four_calls"] = status
            report.check(
                "The account's used minutes are the counted time of its "
                "calls, not their full length",
                abs(status["minutes_used"] * 60 - counted) <= 6
                and full - counted > 250,
                f"account: {status['minutes_used']} minutes used "
                f"({status['minutes_used'] * 60:.0f} s); calls: {counted} s "
                f"counted, {full} s full length",
            )

            # --- 5. Fewer minutes left than the hold is long --------------------
            left = 70
            (await op("PUT", allowance, free_seconds=counted + left)).raise_for_status()
            script, true_few = message_queue(5)
            # After the hold the person talks without end, so only the
            # minutes can end this call.
            talk = (
                '<Say loop="12">We are open on Saturday from nine to five. On '
                "all other days we are open from eight to six.</Say>"
            )
            script = (
                say(FIRST)
                + (pause(20) + say(AGAIN)) * 5
                + pause(3)
                + say(SAM)
                + listen(20, echo(talk))
            )
            print("few-minutes script:", len(echo(script)), "characters")
            few = await call("few_minutes_call", shop.answer_with_script(script))
            report.evidence["few_minutes_left_before_the_call"] = left
            report.check(
                f"With {left} seconds of minutes left, a call with a hold of "
                f"about {true_few:.0f} seconds is not cut during the hold: the "
                "agent gets to the person and talks to him",
                few["duration_seconds"] > true_few + 20
                and "assistant:"
                in (few.get("transcript") or "").split("This is Sam")[-1],
                describe(few, true_few),
            )
            report.check(
                "The minutes count again after the hold: the call is ended "
                f"when its counted time gets to the {left} seconds that were "
                "left, 10 seconds more at most",
                left - 3 <= few["usage_record"]["billable_seconds"] <= left + 10
                and few["duration_seconds"] < true_few + left + 25,
                describe(few, true_few)
                + f"; ended by: {few.get('ended_by')}, {few.get('disposition')}",
            )
            blocked = await lena_tool("get_account_status")
            report.evidence["account_status_at_the_end"] = blocked
            report.check(
                "After that call the account has no minutes left and cannot call",
                blocked["can_call"] is False and blocked["minutes_remaining"] == 0,
                f"can_call {blocked['can_call']}, minutes_remaining "
                f"{blocked['minutes_remaining']}",
            )
        finally:
            await phone.hang_up()
            await shop.hang_up()
            await op("POST", "oauth/reset-limits")
            await op("POST", "phone-identities/release", **me)
            for organization_id in made:
                closed = await op("POST", f"accounts/{organization_id}/close")
                print(f"closed account {organization_id}: HTTP {closed.status_code}")
            if database is not None:
                await database.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--operator-url", required=True)
    parser.add_argument("--operator-token", required=True)
    parser.add_argument("--database-url", default="")
    parser.add_argument("--test-phone", required=True)
    parser.add_argument("--shop-phone", required=True)
    parser.add_argument(
        "--twilio-account-sid", default=os.getenv("PLATFORM_TWILIO_ACCOUNT_SID", "")
    )
    parser.add_argument(
        "--twilio-auth-token", default=os.getenv("PLATFORM_TWILIO_AUTH_TOKEN", "")
    )
    parser.add_argument("--out", required=True)
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--quiet", action="store_true")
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
    lines = [
        "# Hold time does not use the account's minutes",
        "",
        f"Service: `{args.base_url}`",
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
