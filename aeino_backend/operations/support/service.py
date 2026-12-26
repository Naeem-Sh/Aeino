"""Business logic for the support module."""

import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.schema import MeOut

from .crud import (
    crud_create_message,
    crud_create_ticket,
    crud_get_messages,
    crud_get_ticket,
    crud_list_tickets_admin,
    crud_list_tickets_for_user,
    crud_mark_read_by_agent,
    crud_unread_count_by_agent,
)
from .models import SupportTicket
from .schema import (
    CreateTicketBody,
    MessageOut,
    SendMessageBody,
    TicketListOut,
    TicketMessagesOut,
    TicketStatusOut,
    TicketSummaryOut,
    UpdateTicketStatusBody,
)

_CLOSED_STATUSES = {"resolved", "closed"}


def _resolve_ticket_access(
    ticket: SupportTicket,
    current_user: MeOut | None,
    session_token: str | None,
) -> None:
    """Raise 403 if the caller does not own this ticket."""
    if current_user is not None:
        if ticket.user_id != current_user.id:
            raise app_error(403, ErrorCode.FORBIDDEN)
    else:
        if not session_token or ticket.guest_session_token != session_token:
            raise app_error(403, ErrorCode.FORBIDDEN)


async def svc_create_ticket(
    db: AsyncSession,
    body: CreateTicketBody,
    current_user: MeOut | None,
) -> dict[str, object]:
    # Guest callers must supply identity.
    if current_user is None:
        if not body.guest_name or not body.guest_phone:
            raise app_error(422, ErrorCode.SUPPORT_GUEST_IDENTITY_REQUIRED)

    session_token = None if current_user else secrets.token_urlsafe(32)

    ticket = await crud_create_ticket(
        db,
        user_id=current_user.id if current_user else None,
        guest_name=body.guest_name,
        guest_phone=body.guest_phone,
        guest_session_token=session_token,
        subject=body.subject,
        channel=body.channel,
        status="open",
    )

    sender_name = (current_user.full_name if current_user else body.guest_name) or "مهمان"
    await crud_create_message(
        db,
        ticket_id=ticket.id,
        sender_type="user",
        sender_name=sender_name,
        content=body.first_message,
    )
    await db.commit()

    return {
        "ticket_id": ticket.id,
        "session_token": session_token,
        "status": ticket.status,
        "channel": ticket.channel,
    }


async def svc_get_messages(
    db: AsyncSession,
    ticket_id: int,
    current_user: MeOut | None,
    session_token: str | None,
) -> TicketMessagesOut:
    ticket = await crud_get_ticket(db, ticket_id)
    if ticket is None:
        raise app_error(404, ErrorCode.SUPPORT_TICKET_NOT_FOUND)
    _resolve_ticket_access(ticket, current_user, session_token)

    messages = await crud_get_messages(db, ticket_id)
    return TicketMessagesOut(
        ticket_id=int(ticket.id),
        subject=str(ticket.subject),
        status=str(ticket.status),
        channel=str(ticket.channel),
        messages=[
            MessageOut(
                id=int(m.id),
                sender_type=str(m.sender_type),
                sender_name=str(m.sender_name),
                content=str(m.content),
                created_at=m.created_at,
            )
            for m in messages
        ],
    )


async def svc_send_message(
    db: AsyncSession,
    ticket_id: int,
    body: SendMessageBody,
    current_user: MeOut | None,
) -> dict[str, object]:
    ticket = await crud_get_ticket(db, ticket_id)
    if ticket is None:
        raise app_error(404, ErrorCode.SUPPORT_TICKET_NOT_FOUND)
    _resolve_ticket_access(ticket, current_user, body.session_token)

    if ticket.status in _CLOSED_STATUSES:
        raise app_error(400, ErrorCode.SUPPORT_TICKET_CLOSED)

    sender_name = (current_user.full_name if current_user else None) or ticket.guest_name or "مهمان"
    msg = await crud_create_message(
        db,
        ticket_id=ticket_id,
        sender_type="user",
        sender_name=sender_name,
        content=body.content,
    )
    await db.commit()
    await db.refresh(msg)

    return {
        "id": msg.id,
        "sender_type": msg.sender_type,
        "sender_name": msg.sender_name,
        "content": msg.content,
        "created_at": msg.created_at,
    }


async def svc_list_my_tickets(db: AsyncSession, user_id: int) -> TicketListOut:
    rows = await crud_list_tickets_for_user(db, user_id)
    items = [
        TicketSummaryOut(
            id=r.id,
            subject=r.subject,
            channel=r.channel,
            status=r.status,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return TicketListOut(tickets=items, total=len(items))


# ─── admin ────────────────────────────────────────────────────────────────────


async def svc_admin_list_tickets(
    db: AsyncSession,
    status: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> TicketListOut:
    tickets, total = await crud_list_tickets_admin(db, status=status, skip=skip, limit=limit)
    items = []
    for t in tickets:
        unread = await crud_unread_count_by_agent(db, t.id)
        items.append(
            TicketSummaryOut(
                id=t.id,
                subject=t.subject,
                channel=t.channel,
                status=t.status,
                created_at=t.created_at,
                guest_name=t.guest_name,
                guest_phone=t.guest_phone,
                user_id=t.user_id,
                unread_count=unread,
            )
        )
    return TicketListOut(tickets=items, total=total)


async def svc_admin_get_messages(db: AsyncSession, ticket_id: int) -> TicketMessagesOut:
    ticket = await crud_get_ticket(db, ticket_id)
    if ticket is None:
        raise app_error(404, ErrorCode.SUPPORT_TICKET_NOT_FOUND)

    messages = await crud_get_messages(db, ticket_id)
    await crud_mark_read_by_agent(db, ticket_id)
    await db.commit()

    return TicketMessagesOut(
        ticket_id=int(ticket.id),
        subject=str(ticket.subject),
        status=str(ticket.status),
        channel=str(ticket.channel),
        messages=[
            MessageOut(
                id=int(m.id),
                sender_type=str(m.sender_type),
                sender_name=str(m.sender_name),
                content=str(m.content),
                created_at=m.created_at,
            )
            for m in messages
        ],
    )


async def svc_admin_reply(
    db: AsyncSession,
    ticket_id: int,
    content: str,
    agent_name: str,
) -> MessageOut:
    ticket = await crud_get_ticket(db, ticket_id)
    if ticket is None:
        raise app_error(404, ErrorCode.SUPPORT_TICKET_NOT_FOUND)
    if ticket.status in _CLOSED_STATUSES:
        raise app_error(400, ErrorCode.SUPPORT_TICKET_CLOSED)

    # Auto-advance status to in_progress on first agent reply.
    if ticket.status == "open":
        ticket.status = "in_progress"

    msg = await crud_create_message(
        db,
        ticket_id=ticket_id,
        sender_type="agent",
        sender_name=agent_name,
        content=content,
    )
    await db.commit()
    await db.refresh(msg)

    return MessageOut(
        id=int(msg.id),
        sender_type=str(msg.sender_type),
        sender_name=str(msg.sender_name),
        content=str(msg.content),
        created_at=msg.created_at,
    )


async def svc_admin_update_status(
    db: AsyncSession, ticket_id: int, body: UpdateTicketStatusBody
) -> TicketStatusOut:
    ticket = await crud_get_ticket(db, ticket_id)
    if ticket is None:
        raise app_error(404, ErrorCode.SUPPORT_TICKET_NOT_FOUND)

    ticket.status = body.status
    await db.commit()
    return TicketStatusOut(ticket_id=ticket_id, status=str(ticket.status))
