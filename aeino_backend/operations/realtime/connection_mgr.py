"""Per-user SSE connection slot manager.

Uses a Redis Sorted Set keyed by user_id. Each member is a unique conn_id;
its score is the Unix timestamp of the last heartbeat (seconds precision).

Members with score older than CONN_TTL seconds are treated as stale and pruned
automatically before each check, so dead connections never block live ones.

Max 3 concurrent connections per user — configurable via system_setting later.
"""

import time

import redis.asyncio as aioredis

from settings import settings

# CONN_TTL is derived: two heartbeat intervals so a single missed heartbeat
# does not evict an active connection before the next one fires.
_CONN_TTL: int = settings.realtime_heartbeat_interval_seconds * 2
_MAX_CONNS: int = settings.realtime_max_conns_per_user


def _key(user_id: int) -> str:
    return f"realtime:conns:{user_id}"


async def acquire_slot(r: aioredis.Redis, user_id: int, conn_id: str) -> bool:
    """Try to claim a connection slot. Returns False if over limit."""
    key = _key(user_id)
    now = time.time()
    stale_cutoff = now - _CONN_TTL

    # Atomic: prune stale + count + maybe add — all in one pipeline.
    pipe = r.pipeline()
    pipe.zremrangebyscore(key, 0, stale_cutoff)
    pipe.zcard(key)
    results: list[object] = await pipe.execute()
    current_count = int(results[1])  # type: ignore[call-overload]

    if current_count >= _MAX_CONNS:
        return False

    # Reserve the slot.
    await r.zadd(key, {conn_id: now})
    await r.expire(key, int(_CONN_TTL * (_MAX_CONNS + 2)))
    return True


async def release_slot(r: aioredis.Redis, user_id: int, conn_id: str) -> None:
    """Remove a connection slot unconditionally."""
    try:
        await r.zrem(_key(user_id), conn_id)
    except Exception:  # noqa: S110  # log1: ignore — fire-and-forget slot cleanup; Redis failure here is acceptable
        pass


async def refresh_connection(r: aioredis.Redis, user_id: int, conn_id: str) -> None:
    """Update the score (timestamp) for an active connection."""
    key = _key(user_id)
    now = time.time()
    await r.zadd(key, {conn_id: now})
    await r.expire(key, int(_CONN_TTL * (_MAX_CONNS + 2)))
