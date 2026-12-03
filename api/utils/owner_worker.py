"""Send a request to the web process that runs a call.

A call lives in the memory of one web process: its media socket, its pipeline,
and a direct talk with the user. Some later requests must reach that same
process: the media socket that Twilio opens again after a key press, and
Twilio's requests for the call that brings the user in. With more than one web
process, the proxy would give such a request to any process.

So a URL that must reach this process gets the prefix ``/w/<index>``. The proxy
sends ``/w/<index>/...`` to the process with that index (see
``deploy/platform/Caddyfile``). The process removes the prefix here, before the
routes see the path.

``WORKER_INDEX`` is set by ``scripts/start_services_docker.sh``: process ``i``
listens on ``UVICORN_BASE_PORT + i``. Without it the index is 0.

Ways this can fail, and what happens:

- The proxy has no rule for the prefix and there is one process. The request
  arrives with the prefix and index 0; the prefix is removed. Nothing is lost.
- The proxy has no rule for the prefix and there are more processes. A request
  for another index arrives here. It gets HTTP 421 (a socket is refused) and an
  error in the log. The feature fails for that call; the fix is the proxy rule.
- The process with that index is gone (restart). Its calls are gone too. The
  proxy answers 502 and Twilio ends that leg.
- Someone sends a prefix by hand. The prefix selects a process only; the routes
  behind it check the request as before.
"""

import os
import re
from urllib.parse import urlsplit, urlunsplit

from loguru import logger
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

WORKER_INDEX = int(os.getenv("WORKER_INDEX", "0"))
_BASE_PORT = int(os.getenv("UVICORN_BASE_PORT", "8000"))
# One digit: the proxy rule builds the port from it.
_PREFIX = re.compile(r"/w/([0-9])(/.*)")


def owner_url(url: str) -> str:
    """The public URL that reaches this process and no other."""
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/w/{WORKER_INDEX}{parts.path}"))


def worker_address(index: int) -> str:
    """Where another web process of this server listens. Not public."""
    return f"http://127.0.0.1:{_BASE_PORT + index}"


class OwnerWorkerMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        match = (
            _PREFIX.fullmatch(scope["path"])
            if scope["type"] in ("http", "websocket")
            else None
        )
        if match is None:
            await self.app(scope, receive, send)
            return
        if int(match.group(1)) != WORKER_INDEX:
            logger.error(
                f"A request for web process {match.group(1)} came to process "
                f"{WORKER_INDEX}. The proxy has no rule for /w/<index>."
            )
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            response = PlainTextResponse("Wrong web process", status_code=421)
            await response(scope, receive, send)
            return
        path = match.group(2)
        raw = scope.get("raw_path")
        scope = {**scope, "path": path}
        if raw is not None:
            scope["raw_path"] = raw[len(f"/w/{WORKER_INDEX}") :]
        await self.app(scope, receive, send)
