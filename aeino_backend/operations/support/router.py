"""Public support router — /api/support/*

Auth policy: CSRF-exempt (guests have no session cookie) — callers use either
a session cookie (authenticated users) or a `session_token` field in the body
(guests). This router is listed alongside OTP and payment-callback as the set
of public endpoints that intentionally bypass the double-submit CSRF guard.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import optional_current_user
from operations.auth.schema import MeOut

from .schema import (
    CreateTicketBody,
    CreateTicketOut,
    SendMessageBody,
    TicketListOut,
    TicketMessagesOut,
)
from .service import (
    svc_create_ticket,
    svc_get_messages,
    svc_list_my_tickets,
    svc_send_message,
)

router = APIRouter(prefix="/api/support", tags=["support"])


@router.post("/tickets", response_model=CreateTicketOut)
async def create_ticket(
    body: CreateTicketBody,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[MeOut | None, Depends(optional_current_user)],
) -> CreateTicketOut:
    """Open a new support ticket or chat session."""
    result = await svc_create_ticket(db, body, current_user)
    return CreateTicketOut(**result)


@router.get("/tickets/{ticket_id}/messages", response_model=TicketMessagesOut)
async def get_messages(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[MeOut | None, Depends(optional_current_user)],
    session_token: Annotated[str | None, Query()] = None,
) -> TicketMessagesOut:
    """Poll for messages in a ticket thread. Guests pass ?session_token=."""
    return await svc_get_messages(db, ticket_id, current_user, session_token)


@router.post("/tickets/{ticket_id}/messages", response_model=dict)
async def send_message(
    ticket_id: int,
    body: SendMessageBody,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[MeOut | None, Depends(optional_current_user)],
) -> dict[str, object]:
    """Send a message on a ticket thread."""
    return await svc_send_message(db, ticket_id, body, current_user)


@router.get("/tickets", response_model=TicketListOut)
async def list_my_tickets(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[MeOut | None, Depends(optional_current_user)],
) -> TicketListOut:
    """List tickets for the authenticated user (dashboard support history)."""
    if current_user is None:
        return TicketListOut(tickets=[], total=0)
    return await svc_list_my_tickets(db, current_user.id)
