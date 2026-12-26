"""Database access layer for the support module."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import SupportMessage, SupportTicket


async def crud_create_ticket(db: AsyncSession, **kwargs) -> SupportTicket:
    ticket = SupportTicket(**kwargs)
    db.add(ticket)
    await db.flush()
    return ticket


async def crud_get_ticket(db: AsyncSession, ticket_id: int) -> SupportTicket | None:
    stmt = select(SupportTicket).where(SupportTicket.id == ticket_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def crud_get_ticket_by_token(db: AsyncSession, token: str) -> SupportTicket | None:
    stmt = select(SupportTicket).where(
        SupportTicket.guest_session_token == token
    )  # st2: ignore — SQLAlchemy WHERE clause
    return (await db.execute(stmt)).scalar_one_or_none()


async def crud_create_message(db: AsyncSession, **kwargs) -> SupportMessage:
    msg = SupportMessage(**kwargs)
    db.add(msg)
    await db.flush()
    return msg


async def crud_get_messages(db: AsyncSession, ticket_id: int) -> list[SupportMessage]:
    stmt = (
        select(SupportMessage)
        .where(SupportMessage.ticket_id == ticket_id)
        .order_by(SupportMessage.created_at)
    )
    return list((await db.execute(stmt)).scalars().all())


async def crud_list_tickets_for_user(db: AsyncSession, user_id: int) -> list[SupportTicket]:
    stmt = (
        select(SupportTicket)
        .where(SupportTicket.user_id == user_id)
        .order_by(SupportTicket.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def crud_list_tickets_admin(
    db: AsyncSession,
    status: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list, int]:
    base = select(SupportTicket)
    if status:
        base = base.where(SupportTicket.status == status)

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    rows_stmt = base.order_by(SupportTicket.created_at.desc()).offset(skip).limit(limit)
    rows = (await db.execute(rows_stmt)).scalars().all()
    return list(rows), int(total)


async def crud_unread_count_by_agent(db: AsyncSession, ticket_id: int) -> int:
    stmt = (
        select(func.count())
        .select_from(SupportMessage)
        .where(
            SupportMessage.ticket_id == ticket_id,
            SupportMessage.sender_type == "user",
            SupportMessage.is_read_by_agent.is_(False),
        )
    )
    return int((await db.execute(stmt)).scalar_one())


async def crud_mark_read_by_agent(db: AsyncSession, ticket_id: int) -> None:
    from sqlalchemy import update

    await db.execute(
        update(SupportMessage)
        .where(
            SupportMessage.ticket_id == ticket_id,
            SupportMessage.sender_type == "user",
            SupportMessage.is_read_by_agent.is_(False),
        )
        .values(is_read_by_agent=True)
    )
