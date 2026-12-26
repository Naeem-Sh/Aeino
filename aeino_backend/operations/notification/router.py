"""FastAPI router for the notification module.

Host-facing surface is read-only *about message text*: a user can fetch the
rendered body of an admin-authored lifecycle message and read what was sent to
them, but cannot author or override any message body. All bodies are owned by
admins through /api/admin/message-templates.

Inbox surface (ADR 0038) — «دعوت‌نامه‌ها و پیام‌ها»:

    GET  /api/notifications/inbox               — paginated, own messages only
    GET  /api/notifications/inbox/unread-count  — the avatar badge
    POST /api/notifications/inbox/read?id=…     — open one
    POST /api/notifications/inbox/read-all      — open every unread one

Every inbox endpoint scopes to ``current_user.id`` inside the query; none of
them takes a user id from the client.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from errors import ErrorCode, app_error
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.models import User
from operations.auth.schema import MeOut

from .schema import (
    InboxListOut,
    InboxMarkReadOut,
    InboxUnreadOut,
    PushTokenIn,
    RenderedMessageOut,
)
from .service import (
    svc_inbox_unread_count,
    svc_list_inbox,
    svc_mark_all_inbox_read,
    svc_mark_inbox_read,
    svc_render_lifecycle_message,
)
from .templates import ALL_LIFECYCLE_TRIGGERS

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


# ─────────────── Mobile push token ───────────────


@router.post(
    "/push-token",
    status_code=204,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def register_push_token(
    body: PushTokenIn,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    """Register or refresh an Expo push token for the authenticated user.

    Called by the mobile app after login. No-op if the token is unchanged.
    Failures are non-critical — the host still receives SMS notifications.
    """
    await db.execute(
        sa_update(User).where(User.id == current_user.id).values(expo_push_token=body.token)
    )
    await db.commit()


@router.get(
    "/rendered-message",
    response_model=RenderedMessageOut,
    dependencies=[Depends(get_current_user)],
)
async def get_rendered_message(
    trigger_code: str = Query(..., min_length=2, max_length=80),
    ceremony_id: int | None = Query(None, gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> RenderedMessageOut:
    """Render an admin-editable lifecycle message (banner / modal / prompt).

    Resolves the same template cascade the dispatcher uses, so the in-app
    copy stays in lock-step with the SMS body for triggers that have both
    surfaces (``ceremony.published.host``).
    """
    if trigger_code not in ALL_LIFECYCLE_TRIGGERS:
        raise app_error(400, ErrorCode.NOTIFICATION_INVALID_TRIGGER, trigger=trigger_code)
    rendered = await svc_render_lifecycle_message(
        db,
        trigger_code=trigger_code,
        user_id=current_user.id,
        ceremony_id=ceremony_id,
    )
    return RenderedMessageOut(
        trigger_code=str(rendered["trigger_code"]),
        ceremony_id=rendered.get("ceremony_id"),
        body=str(rendered["body"]),
    )


# ─────────────── Inbox — «دعوت‌نامه‌ها و پیام‌ها» (ADR 0038) ───────────────


@router.get(
    "/inbox",
    response_model=InboxListOut,
    dependencies=[Depends(get_current_user)],
)
async def list_inbox(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> InboxListOut:
    """Everything Aeino has ever sent this account, newest first."""
    return await svc_list_inbox(db, user_id=current_user.id, page=page, page_size=page_size)


@router.get(
    "/inbox/unread-count",
    response_model=InboxUnreadOut,
    dependencies=[Depends(get_current_user)],
)
async def get_inbox_unread_count(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> InboxUnreadOut:
    """The badge on the account avatar. Deliberately its own endpoint: it is
    polled on every dashboard screen, and the list query behind it is far more
    expensive than a single COUNT."""
    return await svc_inbox_unread_count(db, user_id=current_user.id)


@router.post(
    "/inbox/read",
    response_model=InboxMarkReadOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def mark_inbox_read(
    id: int = Query(..., ge=1),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> InboxMarkReadOut:
    """Open one message. For an invitation this is also what puts the read mark
    on the host's guest list — see `_propagate_read_receipt`."""
    return await svc_mark_inbox_read(db, user_id=current_user.id, notification_id=id)


@router.post(
    "/inbox/read-all",
    response_model=InboxMarkReadOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def mark_all_inbox_read(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> InboxMarkReadOut:
    return await svc_mark_all_inbox_read(db, user_id=current_user.id)
