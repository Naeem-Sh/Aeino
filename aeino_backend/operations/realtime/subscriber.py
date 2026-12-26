"""SSE subscriber — async generator consumed by the router's StreamingResponse.

Flow:
  1. Replay buffer (newest-first list, reversed to oldest-first for the client).
     Events with id <= last_event_id are skipped (client reconnect de-dup).
  2. Subscribe to the Redis pub/sub channel.
  3. Yield new events as they arrive.
  4. Emit a heartbeat comment every HEARTBEAT_INTERVAL seconds to keep the
     connection alive through proxies/load-balancers.
  5. Refresh the per-user connection TTL on every heartbeat.

The caller is responsible for registering + unregistering the connection slot
(via connection_mgr). The generator cleans up its own pub/sub handle in finally.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator

from settings import settings

from .connection_mgr import refresh_connection
from .publisher import get_realtime_redis

logger = logging.getLogger(__name__)


def _sse_line(event_id: str, event_type: str, data: str) -> str:
    return f"id: {event_id}\nevent: {event_type}\ndata: {data}\n\n"


def _heartbeat_line() -> str:
    return ": heartbeat\n\n"


async def stream_ceremony_events(
    ceremony_id: int,
    user_id: int,
    conn_id: str,
    last_event_id: str | None,
) -> AsyncGenerator[str]:
    """Async generator of SSE-formatted strings for one client connection."""
    r = get_realtime_redis()
    buf_key = f"ceremony:{ceremony_id}:buf"
    channel = f"ceremony:{ceremony_id}:events"

    # ── Phase 1: replay buffer ──────────────────────────────────────────────
    raw_buffer: list[str] = await r.lrange(buf_key, 0, -1)
    # lrange returns newest-first (LPUSH), reverse for oldest-first delivery.
    for raw in reversed(raw_buffer):
        try:
            msg = json.loads(raw)
            evt_id: str = str(msg.get("id", "0"))
            if last_event_id is not None and int(evt_id) <= int(last_event_id):
                continue
            yield _sse_line(
                evt_id,
                str(msg.get("event", "gift")),
                json.dumps(msg.get("data", {}), ensure_ascii=False),
            )
        except Exception:  # noqa: S112  # log1: ignore — skip malformed historical messages; streaming resilience
            continue

    # ── Phase 2: live subscription ──────────────────────────────────────────
    pubsub = r.pubsub()
    await pubsub.subscribe(channel)

    last_heartbeat = time.monotonic()
    try:
        while True:
            # Non-blocking poll with 1s timeout so heartbeat fires on schedule.
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message.get("type") == "message":
                try:
                    msg = json.loads(str(message["data"]))
                    evt_id = str(msg.get("id", "0"))
                    yield _sse_line(
                        evt_id,
                        str(msg.get("event", "gift")),
                        json.dumps(msg.get("data", {}), ensure_ascii=False),
                    )
                except Exception:  # noqa: S110  # log1: ignore — skip malformed live message; streaming resilience
                    pass

            now = time.monotonic()
            if now - last_heartbeat >= settings.realtime_heartbeat_interval_seconds:
                yield _heartbeat_line()
                last_heartbeat = now
                # Refresh the per-user slot TTL so stale-connection cleanup
                # doesn't evict an active connection.
                try:
                    await refresh_connection(r, user_id, conn_id)
                except Exception:  # noqa: S110  # log1: ignore — heartbeat TTL refresh is best-effort
                    pass

            # Yield control so other coroutines can run.
            await asyncio.sleep(0)
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception:  # noqa: S110  # log1: ignore — cleanup on disconnect; silence is correct here
            pass
