"""CRUD layer for IP blocklist — raw DB access, no business logic."""

from datetime import UTC, datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import IpBlocklist


async def crud_is_ip_blocked(db: AsyncSession, ip: str) -> bool:
    """True if IP is blocked and not expired."""
    now = datetime.now(tz=UTC)
    stmt = (
        select(func.count())
        .select_from(IpBlocklist)
        .where(
            IpBlocklist.ip == ip,
            or_(IpBlocklist.expires_at.is_(None), IpBlocklist.expires_at > now),
        )
    )
    result = await db.execute(stmt)
    return (result.scalar() or 0) > 0


async def crud_list_blocked_ips(
    db: AsyncSession, page: int = 1, page_size: int = 50
) -> tuple[list[IpBlocklist], int]:
    total_stmt = select(func.count()).select_from(IpBlocklist)
    total = (await db.execute(total_stmt)).scalar() or 0
    stmt = (
        select(IpBlocklist)
        .order_by(IpBlocklist.blocked_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), total


async def crud_get_blocked_ip(db: AsyncSession, ip: str) -> IpBlocklist | None:
    return await db.get(IpBlocklist, ip)


async def crud_block_ip(
    db: AsyncSession,
    ip: str,
    reason: str,
    blocked_by_user_id: int | None,
    expires_at: datetime | None,
) -> IpBlocklist:
    entry = IpBlocklist(
        ip=ip,
        reason=reason,
        blocked_by_user_id=blocked_by_user_id,
        expires_at=expires_at,
        blocked_at=datetime.now(UTC).replace(tzinfo=None),  # column is TIMESTAMP WITHOUT TIME ZONE
    )
    db.add(entry)
    await db.flush()
    return entry


async def crud_unblock_ip(db: AsyncSession, ip: str) -> bool:
    stmt = delete(IpBlocklist).where(IpBlocklist.ip == ip)
    result = await db.execute(stmt)
    return (result.rowcount or 0) > 0
