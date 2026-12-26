"""Admin support router — /api/admin/support/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)
from operations.support.schema import (
    MessageOut,
    SendMessageBody,
    TicketListOut,
    TicketMessagesOut,
    TicketStatusOut,
    UpdateTicketStatusBody,
)
from operations.support.service import (
    svc_admin_get_messages,
    svc_admin_list_tickets,
    svc_admin_reply,
    svc_admin_update_status,
)

from .schema import UserJourneyOut
from .service import svc_get_user_journey

router = APIRouter(
    prefix="/api/admin/support",
    tags=["admin.support"],
    dependencies=[Depends(get_admin_user)],
)


@router.get(
    "/user-journey",
    response_model=UserJourneyOut,
    dependencies=[Depends(require_admin_permission("user_journey", "can_view"))],
)
async def get_user_journey(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    user_id: Annotated[int | None, Query(gt=0)] = None,
    phone: Annotated[str | None, Query(min_length=10, max_length=20)] = None,
) -> UserJourneyOut:
    """Return the full activity timeline for a single host user."""
    return await svc_get_user_journey(db, user_id=user_id, phone=phone)


@router.get(
    "/tickets",
    response_model=TicketListOut,
    dependencies=[Depends(require_admin_permission("support_ticket", "can_view"))],
)
async def list_tickets(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    status: Annotated[str | None, Query(pattern="^(open|in_progress|resolved|closed)$")] = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> TicketListOut:
    """List all support tickets with optional status filter."""
    return await svc_admin_list_tickets(db, status=status, skip=skip, limit=limit)


@router.get(
    "/tickets/{ticket_id}/messages",
    response_model=TicketMessagesOut,
    dependencies=[Depends(require_admin_permission("support_ticket", "can_view"))],
)
async def get_ticket_messages(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> TicketMessagesOut:
    """Fetch the full message thread for a ticket. Marks user messages as read."""
    return await svc_admin_get_messages(db, ticket_id)


@router.post(
    "/tickets/{ticket_id}/messages",
    response_model=MessageOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("support_ticket", "can_edit")),
    ],
)
async def reply_to_ticket(
    ticket_id: int,
    body: SendMessageBody,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
) -> MessageOut:
    """Send an agent reply on a ticket thread."""
    return await svc_admin_reply(db, ticket_id, body.content, str(admin["full_name"]))


@router.put(
    "/tickets/{ticket_id}/status",
    response_model=TicketStatusOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("support_ticket", "can_edit")),
    ],
)
async def update_ticket_status(
    ticket_id: int,
    body: UpdateTicketStatusBody,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> TicketStatusOut:
    """Change the status of a support ticket."""
    return await svc_admin_update_status(db, ticket_id, body)
