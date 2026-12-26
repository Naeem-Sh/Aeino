"""Async audit log writer.

The middleware enqueues sanitized payloads onto a bounded asyncio.Queue.
A single background task drains the queue and writes rows in batches.

If the queue is full (overflow), a warning is logged to stdout — the event
is dropped from DB but never silently. This trades a tiny chance of loss
under extreme load for never blocking the request path.
"""

import asyncio
import logging
from typing import Any

from sqlalchemy.ext.asyncio import async_sessionmaker

from database import AsyncSessionLocal

from .models import AuditLog

logger = logging.getLogger(__name__)

_ADMIN_ROLES = frozenset({"admin", "super_admin", "support"})


def actor_type_for_role(actor_role: str | None) -> str | None:
    """Map a stored actor_role to the actor_type id-space marker (ADR 0039).

    Since staff live in their own table, actor_user_id is no longer globally
    unique — actor_type says which table an id points into.
    """
    if actor_role is None:
        return None
    if actor_role in _ADMIN_ROLES:
        return "admin"
    if actor_role == "host":
        return "host"
    if actor_role.startswith("system"):
        return "system"
    return None


def actor_type_for_event(event_type: str) -> str:
    """Login-event actor_type from the event_type prefix (host.* / admin.*)."""
    if event_type.startswith("admin."):
        return "admin"
    if event_type.startswith("host."):
        return "host"
    return "system"


_QUEUE: asyncio.Queue[dict[str, Any]] | None = None
_WORKER_TASK: asyncio.Task[None] | None = None
_QUEUE_MAX = 5000
_BATCH_SIZE = 50
_DRAIN_TIMEOUT = 1.0
_ERROR_BACKOFF_SECONDS = 0.5


def _ensure_queue() -> asyncio.Queue[dict[str, Any]]:
    global _QUEUE
    if _QUEUE is None:
        _QUEUE = asyncio.Queue(maxsize=_QUEUE_MAX)
    return _QUEUE


async def enqueue_audit(payload: dict[str, Any]) -> None:
    """Non-blocking enqueue. Drops on overflow with a stdout warning."""
    q = _ensure_queue()
    try:
        q.put_nowait(payload)
    except asyncio.QueueFull:
        logger.warning(
            "audit_queue_full — dropping event %s %s",
            payload.get("request_method"),
            payload.get("request_path"),
        )


async def _drain_one_batch(
    q: asyncio.Queue[dict[str, Any]], session_factory: async_sessionmaker
) -> int:
    batch: list[dict[str, Any]] = []
    try:
        first = await asyncio.wait_for(q.get(), timeout=_DRAIN_TIMEOUT)
        batch.append(first)
    except TimeoutError:  # log1: ignore — queue drain timeout; expected when queue is empty
        return 0

    while len(batch) < _BATCH_SIZE:
        try:
            batch.append(q.get_nowait())
        except asyncio.QueueEmpty:  # log1: ignore — batch drain exhausted queue; expected
            break

    async with session_factory() as session:
        try:
            session.add_all(AuditLog(**p) for p in batch)
            await session.commit()
        except Exception as err:
            await session.rollback()
            logger.exception("audit_write_failed: %s — batch_size=%d", err, len(batch))
    return len(batch)


async def _worker_loop() -> None:
    q = _ensure_queue()
    while True:
        try:
            await _drain_one_batch(q, AsyncSessionLocal)
        except asyncio.CancelledError:  # log1: ignore — worker loop cancelled; clean shutdown
            break
        except Exception as err:
            # Keep going; never let one bad event take down the writer
            logger.exception("audit_worker_loop_err: %s", err)
            await asyncio.sleep(_ERROR_BACKOFF_SECONDS)


def start_audit_worker() -> None:
    global _WORKER_TASK
    if _WORKER_TASK is not None and not _WORKER_TASK.done():
        return
    _WORKER_TASK = asyncio.create_task(_worker_loop(), name="audit_writer")
    logger.info("audit writer started")


async def stop_audit_worker() -> None:
    global _WORKER_TASK
    if _WORKER_TASK is None:
        return
    _WORKER_TASK.cancel()
    try:
        await _WORKER_TASK
    except asyncio.CancelledError:  # log1: ignore — task lifecycle; cancellation is expected
        pass
    # Drain remaining
    q = _ensure_queue()
    while not q.empty():
        await _drain_one_batch(q, AsyncSessionLocal)
    logger.info("audit writer stopped")


# ─────────────── Direct-write API (for explicit service-layer events) ───────────────


async def record_admin_action(
    *,
    actor_user_id: int | None,
    actor_role: str | None = None,
    actor_type: str | None = None,
    action: str,
    resource_type: str,
    resource_id: int | None,
    request_method: str = "POST",
    request_path: str = "",
    ip_address: str = "0.0.0.0",
    user_agent: str | None = None,
    request_id: str | None = None,
    status_code: int = 200,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Enqueue an explicit service-layer audit event.

    Used by service/router code to log a discrete business action (e.g.
    a ``*_verified_at`` toggle) on top of the per-request audit row the
    middleware writes automatically. Goes through the same bounded queue
    + batch writer as middleware events.
    """
    payload: dict[str, Any] = {
        "actor_user_id": actor_user_id,
        "actor_type": actor_type or actor_type_for_role(actor_role),
        "actor_role": actor_role,
        "action": action[:80],
        "resource_type": resource_type[:50],
        "resource_id": resource_id,
        "request_method": request_method[:10],
        "request_path": (request_path or "")[:500],
        "ip_address": ip_address[:64],
        "user_agent": (user_agent or "")[:500] or None,
        "request_id": request_id,
        "status_code": status_code,
        "metadata_json": metadata,
    }
    await enqueue_audit(payload)


async def write_login_event(
    user_id: int,
    event_type: str,
    success: bool,
    ip: str,
    user_agent: str | None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Synchronous (committed) login event — bypass the queue.

    Login events are low-volume and the immediate consistency is useful for
    the User Detail page.
    """
    from .models import LoginEvent

    async with AsyncSessionLocal() as session:
        session.add(
            LoginEvent(
                user_id=user_id,
                actor_type=actor_type_for_event(event_type),
                event_type=event_type,
                success=success,
                ip_address=ip,
                user_agent=(user_agent or "")[:500] or None,
                metadata_json=metadata,
            )
        )
        await session.commit()
