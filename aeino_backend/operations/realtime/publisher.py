"""SSE event publisher.

Writes to two Redis structures on DB 2 per ceremony:
  - Pub/Sub channel  ``ceremony:{id}:events``   — wakes subscribed SSE streams
  - List buffer      ``ceremony:{id}:buf``       — last 50 events, TTL 10 min

Both operations are fire-and-forget from the caller's perspective:
exceptions are caught and logged but never re-raised so a Redis hiccup
never fails a payment confirmation or refund action.
"""

import json
import logging
import time

import redis.asyncio as aioredis

from settings import settings

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Singleton Redis pool for realtime (DB 2 — separate from session + cache)
# --------------------------------------------------------------------------- #

_realtime_pool: aioredis.Redis | None = None

_BUFFER_MAX: int = settings.realtime_buffer_max_events
_BUFFER_TTL: int = settings.realtime_buffer_ttl_seconds


def get_realtime_redis() -> aioredis.Redis:
    """Lazy singleton connection pool for realtime pub/sub + buffer (DB 2)."""
    global _realtime_pool
    if _realtime_pool is None:
        base = settings.redis_url.rsplit("/", 1)[0]
        _realtime_pool = aioredis.from_url(  # type: ignore[no-untyped-call]
            f"{base}/2",
            decode_responses=True,
            max_connections=30,
            socket_connect_timeout=settings.redis_socket_timeout_seconds,
            socket_timeout=settings.redis_socket_timeout_seconds,
        )
        logger.info("Redis realtime pool created (DB 2)")
    return _realtime_pool


async def close_realtime_pool() -> None:
    global _realtime_pool
    if _realtime_pool is not None:
        await _realtime_pool.aclose()
        logger.info("Redis realtime pool closed")
    _realtime_pool = None


# --------------------------------------------------------------------------- #
# Event publishing
# --------------------------------------------------------------------------- #


async def publish_gift_event(
    ceremony_id: int,
    event_type: str,
    payload: dict[str, object],
) -> None:
    """Publish a ceremony gift event to Redis pub/sub + write to buffer.

    Caller is NOT responsible for catching exceptions — we swallow them here
    so a Redis outage never fails a payment or refund flow.
    """
    try:
        event_id = str(int(time.time() * 1000))  # ms timestamp — monotonic
        message = json.dumps(
            {"id": event_id, "event": event_type, "data": payload},
            ensure_ascii=False,
        )
        channel = f"ceremony:{ceremony_id}:events"
        buf_key = f"ceremony:{ceremony_id}:buf"

        r = get_realtime_redis()
        pipe = r.pipeline()
        # Push to head (LPUSH = newest first), trim to 50, refresh TTL.
        pipe.lpush(buf_key, message)
        pipe.ltrim(buf_key, 0, _BUFFER_MAX - 1)
        pipe.expire(buf_key, _BUFFER_TTL)
        # Publish to channel last so subscribers see fresh buffer first.
        pipe.publish(channel, message)
        await pipe.execute()

        logger.debug("SSE published: ceremony=%s event=%s id=%s", ceremony_id, event_type, event_id)
    except Exception as err:
        logger.warning(
            "SSE publish failed (ceremony=%s event=%s): %s", ceremony_id, event_type, err
        )
