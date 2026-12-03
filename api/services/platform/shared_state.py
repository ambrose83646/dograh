"""State that all web processes of the service share, in Redis.

Ways this can fail, and what happens:

- Redis does not answer. A lock is not taken and the operation fails with an
  error; nothing is changed without the lock. The service needs Redis for the
  call limits too, so this is not a new dependency.
- A process stops while it holds a lock. The lock ends by itself after
  ``LOCK_SECONDS``.
- An operation takes longer than ``LOCK_SECONDS``. The lock ends before the
  operation does, and a second operation can start. The operations under these
  locks are a few database statements; the time is far above what they need.
- More requests wait for one lock than can finish in ``WAIT_SECONDS``. The
  ones that wait too long fail with an error.
"""

from contextlib import asynccontextmanager
from typing import AsyncIterator

import redis.asyncio as aioredis
from loguru import logger
from redis.exceptions import LockError

from api.constants import REDIS_URL

LOCK_SECONDS = 60
WAIT_SECONDS = 30

_redis: aioredis.Redis | None = None


def store() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(REDIS_URL, decode_responses=True)
    return _redis


@asynccontextmanager
async def account_lock(organization_id: int, purpose: str) -> AsyncIterator[None]:
    """One holder at a time for this account and purpose, in all processes."""
    lock = store().lock(
        f"platform:lock:{purpose}:{organization_id}",
        timeout=LOCK_SECONDS,
        blocking_timeout=WAIT_SECONDS,
    )
    if not await lock.acquire():
        raise RuntimeError(
            f"The {purpose} lock of organization {organization_id} was not free "
            f"after {WAIT_SECONDS} seconds"
        )
    try:
        yield
    finally:
        try:
            await lock.release()
        except LockError:
            logger.error(
                f"The {purpose} lock of organization {organization_id} ended "
                "before its operation did"
            )
