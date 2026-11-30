"""Hold periods of a call: time that the account does not pay for.

A hold period is confirmed, not guessed. The agent, after it heard the other
side, reports that it was told to hold. The period then starts where the
last words on the line ended (the other side's or the agent's own): from
there the agent only waited. It ends at the start of the next words from the
other side that the agent answers. Silence alone
never starts a period: a pause in a conversation, a menu, or a slow
connection has no report from the agent.

One case starts earlier than the report. At the start of a call, the answer
check can hear a message that says to wait, and it then waits before the
agent gets its first turn. If the agent's report comes before a conversation
with a person, the period starts at that message.

A period shorter than ``MIN_HOLD_SECONDS`` is not recorded. A short wait is
a part of the conversation, and a menu that connects a call ("one moment,
please") is quiet for some seconds too.

The provider bills the full call. Only the account's minutes and the
longest-call limit pause; a second limit ends a call with a long hold.
"""

import time
from collections.abc import Callable

# The value the agent gives to the keep_listening tool for a hold.
ON_HOLD_REASON = "on_hold"
MIN_HOLD_SECONDS = 30.0
# A wait message at the answer is the start of a hold that the agent
# confirms no later than this.
WAIT_SIGNAL_SECONDS = 120.0


class HoldTracker:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._created = clock()
        self._hold_from: float | None = None
        self._confirmed_at = 0.0
        # Start of the turn of the other side that is in progress or last.
        self._turn_started_at: float | None = None
        # Start of the last turn of the other side that had words.
        self._last_words_at = 0.0
        self._periods: list[tuple[float, float]] = []
        # A wait message that the answer check heard, not yet confirmed.
        self._wait_signal_at: float | None = None
        self._agent_spoke_at: float | None = None
        # End of the last words on the line, from either side.
        self._quiet_since: float | None = None

    @property
    def on_hold(self) -> bool:
        return self._hold_from is not None

    def other_side_started(self) -> None:
        if self._turn_started_at is None:
            self._turn_started_at = self._clock()

    def other_side_said_words(self) -> None:
        """A turn of the other side is complete and the agent gets its words."""
        started = self._turn_started_at
        self._turn_started_at = None
        now = self._clock()
        self._last_words_at = started if started is not None else now
        self._quiet_since = now

    def agent_stopped(self) -> None:
        self._quiet_since = self._clock()

    def wait_message_at_answer(self) -> None:
        """The answer check heard a message that says to wait."""
        if self._wait_signal_at is None and self._hold_from is None:
            self._wait_signal_at = self._clock()

    def hold_confirmed(self) -> None:
        """The agent reports that it was told to hold, or that it still is."""
        now = self._clock()
        if self._hold_from is None:
            start = self._quiet_since if self._quiet_since is not None else now
            signal = self._wait_signal_at
            if signal is not None and now - signal <= WAIT_SIGNAL_SECONDS:
                start = min(start, signal)
            self._hold_from = start
        self._wait_signal_at = None
        self._confirmed_at = now

    def agent_spoke(self) -> None:
        """The agent talks. That ends a hold only if it answers new words.

        Words into hold music (a reminder that the line is quiet) are not an
        answer to a person.
        """
        if self._hold_from is not None:
            if self._last_words_at > self._confirmed_at:
                self._end(self._last_words_at)
        elif self._agent_spoke_at is not None and (
            self._last_words_at > self._agent_spoke_at
        ):
            # The agent answers words that came after its own: a conversation.
            self._wait_signal_at = None
        self._agent_spoke_at = self._clock()

    def agent_acted(self) -> None:
        """The agent pressed keys or got its client: it is not waiting."""
        self._wait_signal_at = None
        if self._hold_from is None:
            return
        if self._last_words_at > self._confirmed_at:
            self._end(self._last_words_at)
        else:
            self._end(self._clock())

    def close(self) -> None:
        """The call is over. An open hold ends now."""
        if self._hold_from is not None:
            self._end(self._clock())

    def _end(self, at: float) -> None:
        start = self._hold_from
        self._hold_from = None
        if start is not None and at - start >= MIN_HOLD_SECONDS:
            self._periods.append((start, at))

    def excluded_seconds(self) -> float:
        """Seconds that do not count now, with a hold that is in progress."""
        total = sum(end - start for start, end in self._periods)
        if self._hold_from is not None:
            running = self._clock() - self._hold_from
            if running >= MIN_HOLD_SECONDS:
                total += running
        return total

    def periods(self, call_started_at: float | None = None) -> list[dict[str, int]]:
        """The recorded periods, as seconds from the start of the call."""
        origin = call_started_at if call_started_at is not None else self._created
        return [
            {
                "from_second": max(0, round(start - origin)),
                "seconds": round(end - start),
            }
            for start, end in self._periods
        ]


def usage_fields(duration_seconds: float, tracker: HoldTracker | None, origin=None):
    """The usage of one call: the full time, and the time that counts."""
    duration = max(0, int(round(duration_seconds or 0)))
    periods = tracker.periods(origin) if tracker is not None else []
    excluded = min(duration, sum(p["seconds"] for p in periods))
    fields: dict = {"billable_seconds": duration - excluded}
    if periods:
        fields["hold_seconds_excluded"] = excluded
        fields["hold_periods"] = periods
    return fields
