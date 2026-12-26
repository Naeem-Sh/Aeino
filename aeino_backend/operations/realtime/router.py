"""FastAPI router for the realtime SSE module.

Single endpoint:
  GET /api/ceremony/events?id=<ceremony_id>

Auth:   get_current_user (session cookie required — guests cannot subscribe).
Gates:
  • Ceremony ownership — host can only subscribe to their own ceremonies.
  • Active window — event_date 00:00 - (window_start_hours_before) to
    event_date + (window_end_hours_after) hours. Outside → 204 No Content.
  • Connection limit — max 3 concurrent SSE connections per user.
    Exceeded → 429 Too Many Requests.

nginx must have:
  proxy_buffering off;
  proxy_read_timeout 1d;
  add_header X-Accel-Buffering no;
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import get_current_user
from operations.auth.schema import MeOut
from operations.ceremony.models import Ceremony

from .connection_mgr import acquire_slot, release_slot
from .publisher import get_realtime_redis
from .subscriber import stream_ceremony_events

router = APIRouter(
    prefix="/api/ceremony",
    tags=["realtime"],
    dependencies=[Depends(get_current_user)],
)

_DEFAULT_WINDOW_BEFORE = 0  # hours before event_date 00:00
_DEFAULT_WINDOW_AFTER = 48  # hours after event_date 00:00


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        val = row["value"]
        return int(val) if isinstance(val, int) else int(str(val))
    except Exception:
        return default


@router.get("/events", response_model=None)
async def ceremony_events(
    ceremony_id: int = Query(..., gt=0, alias="id"),
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> StreamingResponse | Response:
    """Open an SSE stream for real-time gift events on a host's ceremony.

    Returns 204 when outside the active window (client should stop retrying).
    Returns 429 when the per-user connection limit is exceeded.
    """
    # ── 1. Ownership check ──────────────────────────────────────────────────
    stmt = select(
        Ceremony.id,
        Ceremony.host_user_id,
        Ceremony.event_date,
        Ceremony.status,
    ).where(
        Ceremony.id == ceremony_id,
        Ceremony.host_user_id == current_user.id,
    )
    result = await db.execute(stmt)
    ceremony = result.mappings().first()

    if ceremony is None:
        return Response(status_code=404)

    # ── 1b. Published-only guard ────────────────────────────────────────────
    # Ceremonies in pending_payment, closed, archived, or expired are not
    # streamable.  Return 404 (not 403) so non-published state is not leaked.
    if ceremony["status"] != "published":
        return Response(status_code=404)

    # ── 2. Active window check ──────────────────────────────────────────────
    hours_before = await _read_int_setting(
        db, "realtime.window_start_hours_before", _DEFAULT_WINDOW_BEFORE
    )
    hours_after = await _read_int_setting(
        db, "realtime.window_end_hours_after", _DEFAULT_WINDOW_AFTER
    )

    now_utc = datetime.now(UTC)
    event_date = ceremony["event_date"]
    # event_date may be a date or datetime — normalise to UTC midnight.
    if hasattr(event_date, "tzinfo"):
        window_start = event_date.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
            hours=hours_before
        )
    else:
        window_start = datetime(
            event_date.year, event_date.month, event_date.day, tzinfo=UTC
        ) - timedelta(hours=hours_before)

    window_end = window_start + timedelta(hours=hours_before + hours_after)

    if not window_start <= now_utc <= window_end:
        # 204 — browser EventSource will NOT auto-retry on 204.
        return Response(status_code=204)

    # ── 3. Per-user connection limit ────────────────────────────────────────
    r = get_realtime_redis()
    conn_id = uuid.uuid4().hex
    allowed = await acquire_slot(r, current_user.id, conn_id)
    if not allowed:
        return Response(status_code=429, headers={"Retry-After": "60"})

    # ── 4. Stream ───────────────────────────────────────────────────────────
    async def _stream_with_cleanup():
        try:
            async for chunk in stream_ceremony_events(
                ceremony_id=ceremony_id,
                user_id=current_user.id,
                conn_id=conn_id,
                last_event_id=last_event_id,
            ):
                yield chunk
        finally:
            await release_slot(r, current_user.id, conn_id)

    return StreamingResponse(
        _stream_with_cleanup(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
