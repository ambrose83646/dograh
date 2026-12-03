"""Calls that run now, for the progress that get_call_result shows.

The record of a call is written when the call ends. Until then, the facts
about the call are in the memory of the web process that runs it. A request
for the call can come to any web process. So each call writes in Redis which
process runs it, and a process that does not run the call asks that process.

Ways this can fail, and what happens:

- Redis does not answer when the call starts. The call runs. Only the process
  that runs it can show its progress; another process shows the call as the
  database has it (no words until the call ends).
- The other process does not answer, or is gone. The same: the call is shown
  as the database has it.
- The process stopped and did not remove its entry. The entry ends by itself
  after ``ENTRY_SECONDS``; before that, the new process with that index
  answers "no such call".
"""

import hashlib
import hmac
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from loguru import logger

from api.services.platform import shared_state
from api.services.platform.settings import get_platform_settings
from api.utils.owner_worker import WORKER_INDEX, worker_address

# Longer than the longest call.
ENTRY_SECONDS = 3 * 3600
INTERNAL_HEADER = "X-Platform-Internal"


@dataclass
class _LiveCall:
    transcript: Callable[[], str]
    connected_at: float = field(default_factory=time.monotonic)
    direct_talks: list[dict[str, Any]] = field(default_factory=list)


_live: dict[int, _LiveCall] = {}


def _key(workflow_run_id: int) -> str:
    return f"platform:live_call:{workflow_run_id}"


def internal_token() -> str:
    """Proves that a request comes from a web process of this service."""
    secret = get_platform_settings().twilio_auth_token.encode()
    return hmac.new(secret, b"platform-live-call", hashlib.sha256).hexdigest()


async def register(workflow_run_id: int, transcript: Callable[[], str]) -> None:
    """The call is connected. ``transcript`` gives the words so far."""
    _live[workflow_run_id] = _LiveCall(transcript)
    try:
        await shared_state.store().set(
            _key(workflow_run_id), WORKER_INDEX, ex=ENTRY_SECONDS
        )
    except Exception as e:  # noqa: BLE001 - the call must run without it
        logger.warning(f"[run {workflow_run_id}] live call not shared: {e}")


async def unregister(workflow_run_id: int) -> None:
    if _live.pop(workflow_run_id, None) is None:
        return
    try:
        await shared_state.store().delete(_key(workflow_run_id))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[run {workflow_run_id}] live call entry not removed: {e}")


def add_direct_talk(workflow_run_id: int, talk: dict[str, Any]) -> None:
    """A direct talk between the user and the other party is over."""
    call = _live.get(workflow_run_id)
    if call is not None:
        call.direct_talks.append(talk)


def local_progress(workflow_run_id: int) -> dict[str, Any] | None:
    """The call so far, or None when the call does not run in this process."""
    from api.services.platform import conference

    call = _live.get(workflow_run_id)
    if call is None:
        return None
    try:
        transcript = call.transcript()
    except Exception:  # noqa: BLE001 - progress must not break the call record
        transcript = ""
    return {
        "seconds": round(time.monotonic() - call.connected_at),
        "transcript": transcript,
        "direct_talks": list(call.direct_talks),
        "direct_talk_now": conference.direct_talk_now(workflow_run_id),
    }


async def progress(workflow_run_id: int) -> dict[str, Any] | None:
    """The call so far, from the process that runs it. None: no such call."""
    live = local_progress(workflow_run_id)
    if live is not None:
        return live
    try:
        owner = await shared_state.store().get(_key(workflow_run_id))
        if owner is None or int(owner) == WORKER_INDEX:
            return None
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(
                f"{worker_address(int(owner))}"
                f"/api/v1/platform/internal/live-calls/{workflow_run_id}",
                headers={INTERNAL_HEADER: internal_token()},
            )
        response.raise_for_status()
        return response.json()["live"]
    except Exception as e:  # noqa: BLE001 - the stored record is the fallback
        logger.warning(f"[run {workflow_run_id}] progress not read: {e!r}")
        return None
