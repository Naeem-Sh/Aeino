"""Database access for identity suspensions."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.auth.models import User

from .models import IdentitySuspension


async def crud_find_active(db: AsyncSession, subject_type: str, subject_value: str):
    stmt = (
        select(IdentitySuspension.id, IdentitySuspension.reason, IdentitySuspension.created_at)
        .where(IdentitySuspension.subject_type == subject_type)
        .where(IdentitySuspension.subject_value == subject_value)
        .where(IdentitySuspension.lifted_at.is_(None))
        .limit(1)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_any_active(db: AsyncSession, subject_type: str, values: list[str]) -> bool:
    """True when ANY of ``values`` is currently blocked under ``subject_type``.

    One round-trip for the beneficiary pair — the ceremony wizard checks two
    national IDs on every draft save, and two queries there would be two.
    """
    if not values:
        return False
    stmt = (
        select(IdentitySuspension.id)
        .where(IdentitySuspension.subject_type == subject_type)
        .where(IdentitySuspension.subject_value.in_(values))
        .where(IdentitySuspension.lifted_at.is_(None))
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def crud_list_for_ceremony(db: AsyncSession, ceremony_id: int):
    stmt = (
        select(
            IdentitySuspension.id,
            IdentitySuspension.subject_type,
            IdentitySuspension.subject_value,
            IdentitySuspension.origin,
            IdentitySuspension.reason,
            IdentitySuspension.user_id,
            IdentitySuspension.froze_account,
            IdentitySuspension.lifted_at,
            IdentitySuspension.lift_reason,
            IdentitySuspension.created_at,
        )
        .where(IdentitySuspension.ceremony_id == ceremony_id)
        .order_by(IdentitySuspension.created_at.desc())
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_create(
    db: AsyncSession,
    *,
    subject_type: str,
    subject_value: str,
    origin: str,
    ceremony_id: int | None,
    user_id: int | None,
    reason: str,
    created_by_user_id: int,
    froze_account: bool,
):
    row = IdentitySuspension(
        subject_type=subject_type,
        subject_value=subject_value,
        origin=origin,
        ceremony_id=ceremony_id,
        user_id=user_id,
        reason=reason,
        created_by_user_id=created_by_user_id,
        froze_account=froze_account,
    )
    db.add(row)
    await db.flush()
    return row


async def crud_get(db: AsyncSession, suspension_id: int):
    stmt = select(
        IdentitySuspension.id,
        IdentitySuspension.subject_type,
        IdentitySuspension.subject_value,
        IdentitySuspension.ceremony_id,
        IdentitySuspension.user_id,
        IdentitySuspension.froze_account,
        IdentitySuspension.lifted_at,
    ).where(IdentitySuspension.id == suspension_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_lift(
    db: AsyncSession,
    *,
    suspension_id: int,
    lifted_by_user_id: int,
    lift_reason: str | None,
    now: datetime,
) -> int:
    result = await db.execute(
        update(IdentitySuspension)
        .where(IdentitySuspension.id == suspension_id)
        .where(IdentitySuspension.lifted_at.is_(None))
        .values(lifted_at=now, lifted_by_user_id=lifted_by_user_id, lift_reason=lift_reason)
    )
    return int(result.rowcount or 0)


# ─── the account side of a suspension ────────────────────────────────────────


async def crud_find_user_by_national_id(db: AsyncSession, national_id: str):
    stmt = select(User.id, User.phone, User.suspended_at).where(User.national_id == national_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_find_user_by_phone(db: AsyncSession, phone: str):
    stmt = select(User.id, User.national_id, User.suspended_at).where(User.phone == phone)
    return (await db.execute(stmt)).mappings().first()


async def crud_suspend_user_if_active(
    db: AsyncSession, *, user_id: int, reason: str, now: datetime
) -> bool:
    """Freeze the account, leaving an existing suspension note untouched.

    Mirrors the risk module's helper: an admin who already suspended this
    account for another reason keeps their note, because that note is what the
    support desk quotes back to the user. The boolean return is what the
    suspension row records in ``froze_account`` — only a lift of the row that
    actually froze the account may thaw it again.
    """
    result = await db.execute(
        update(User)
        .where(User.id == user_id)
        .where(User.suspended_at.is_(None))
        .values(suspended_at=now, suspended_reason=reason)
    )
    return bool(result.rowcount)


async def crud_unsuspend_user(db: AsyncSession, user_id: int) -> None:
    await db.execute(
        update(User).where(User.id == user_id).values(suspended_at=None, suspended_reason=None)
    )
