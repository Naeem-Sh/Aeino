"""CRUD layer for suspicious-profile flags."""

from datetime import UTC, datetime

from sqlalchemy import distinct, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from operations.auth.models import User
from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.gift.models import Gift
from operations.gift.predicates import gift_is_gateway_paid

from .models import SuspiciousProfileFlag


async def crud_count_distinct_paid_payments(db: AsyncSession, *, user_id: int, ceremony_id: int):
    """Count the DISTINCT settled payments a profile made into one ceremony.

    A multi-honoree submission creates N Gift rows behind ONE PaymentTransaction,
    so counting gift rows would flag a single legitimate payment for three
    relatives as three payments. Counting distinct ``payment_transaction_id`` is
    what "how many times did this person pay" actually means.

    Cash gifts (``payment_transaction_id IS NULL``) are recorded by the host on
    the host's own behalf and never went through a gateway, so they are excluded
    — otherwise every host who logs several cash gifts flags themselves.

    Returns a mapping with ``payment_count`` and ``total_paid_rial``.
    """
    stmt = select(
        func.count(distinct(Gift.payment_transaction_id)).label("payment_count"),
        func.coalesce(func.sum(Gift.total_paid), 0).label("total_paid_rial"),
    ).where(
        Gift.payer_user_id == user_id,
        Gift.ceremony_id == ceremony_id,
        gift_is_gateway_paid(),
    )
    return (await db.execute(stmt)).mappings().one()


async def crud_upsert_flag(
    db: AsyncSession,
    *,
    user_id: int,
    ceremony_id: int,
    phone: str,
    payment_count: int,
    total_paid_rial: int,
    report_threshold: int,
    suspend_threshold: int,
):
    """Insert the flag, or refresh the tally on the existing (user, ceremony) row.

    A re-detection does NOT reopen a flag an admin already dismissed — the count
    and timestamps advance so the reviewer sees the profile kept paying, but
    ``status`` is left alone. Reopening on every new payment would make a
    dismissed flag impossible to keep dismissed.
    """
    now = datetime.now(UTC)
    stmt = (
        pg_insert(SuspiciousProfileFlag)
        .values(
            user_id=user_id,
            ceremony_id=ceremony_id,
            phone=phone,
            payment_count=payment_count,
            total_paid_rial=total_paid_rial,
            report_threshold=report_threshold,
            suspend_threshold=suspend_threshold,
            first_detected_at=now,
            last_detected_at=now,
            status="open",
        )
        .on_conflict_do_update(
            constraint="uq_suspicious_profile_user_ceremony",
            set_={
                "payment_count": payment_count,
                "total_paid_rial": total_paid_rial,
                "report_threshold": report_threshold,
                "suspend_threshold": suspend_threshold,
                "last_detected_at": now,
                "phone": phone,
            },
        )
        .returning(SuspiciousProfileFlag.id, SuspiciousProfileFlag.auto_suspended_at)
    )
    return (await db.execute(stmt)).mappings().one()


async def crud_mark_auto_suspended(db: AsyncSession, flag_id: int) -> None:
    await db.execute(
        update(SuspiciousProfileFlag)
        .where(SuspiciousProfileFlag.id == flag_id)
        .values(auto_suspended_at=datetime.now(UTC))
    )


async def crud_suspend_user_if_active(db: AsyncSession, *, user_id: int, reason: str) -> bool:
    """Stamp ``suspended_at`` only if the user is not already suspended.

    The ``suspended_at IS NULL`` predicate is what makes this idempotent and
    race-safe: two concurrent gateway returns cannot both "win" and overwrite an
    admin's own suspension reason. Returns True when this call did the suspending.
    """
    res = await db.execute(
        update(User)
        .where(User.id == user_id, User.suspended_at.is_(None))
        .values(suspended_at=datetime.now(UTC), suspended_reason=reason)
    )
    return bool(res.rowcount)


async def crud_list_flags(
    db: AsyncSession,
    *,
    status: str | None,
    only_suspended: bool,
    q: str,
    page: int,
    page_size: int,
):
    filters = []
    if status:
        filters.append(SuspiciousProfileFlag.status == status)
    if only_suspended:
        filters.append(SuspiciousProfileFlag.auto_suspended_at.is_not(None))
    if q:
        like = f"%{q.strip()}%"
        filters.append(SuspiciousProfileFlag.phone.ilike(like) | User.full_name.ilike(like))

    base = (
        select(
            SuspiciousProfileFlag.id,
            SuspiciousProfileFlag.user_id,
            SuspiciousProfileFlag.phone,
            SuspiciousProfileFlag.ceremony_id,
            SuspiciousProfileFlag.payment_count,
            SuspiciousProfileFlag.total_paid_rial,
            SuspiciousProfileFlag.report_threshold,
            SuspiciousProfileFlag.suspend_threshold,
            SuspiciousProfileFlag.first_detected_at,
            SuspiciousProfileFlag.last_detected_at,
            SuspiciousProfileFlag.auto_suspended_at,
            SuspiciousProfileFlag.status,
            SuspiciousProfileFlag.reviewed_at,
            SuspiciousProfileFlag.review_note,
            User.full_name.label("full_name"),
            User.suspended_at.label("user_suspended_at"),
            # ceremony_display_name_expr reads CeremonyType.name_fa — the join
            # below is what keeps this from becoming a cartesian product.
            ceremony_display_name_expr().label("ceremony_display_name"),
            Ceremony.short_code.label("ceremony_short_code"),
        )
        .select_from(SuspiciousProfileFlag)
        .join(User, User.id == SuspiciousProfileFlag.user_id)
        .join(Ceremony, Ceremony.id == SuspiciousProfileFlag.ceremony_id)
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .where(*filters)
    )

    total = (
        await db.execute(
            select(func.count())
            .select_from(SuspiciousProfileFlag)
            .join(User, User.id == SuspiciousProfileFlag.user_id)
            .where(*filters)
        )
    ).scalar_one()

    rows = (
        (
            await db.execute(
                base.order_by(SuspiciousProfileFlag.last_detected_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows], total


async def crud_get_flag(db: AsyncSession, flag_id: int):
    stmt = select(
        SuspiciousProfileFlag.id,
        SuspiciousProfileFlag.user_id,
        SuspiciousProfileFlag.status,
        SuspiciousProfileFlag.auto_suspended_at,
    ).where(SuspiciousProfileFlag.id == flag_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_review_flag(
    db: AsyncSession,
    *,
    flag_id: int,
    status: str,
    reviewed_by_user_id: int,
    note: str | None,
) -> None:
    await db.execute(
        update(SuspiciousProfileFlag)
        .where(SuspiciousProfileFlag.id == flag_id)
        .values(
            status=status,
            reviewed_by_user_id=reviewed_by_user_id,
            reviewed_at=datetime.now(UTC),
            review_note=note,
        )
    )


async def crud_count_open_flags(db: AsyncSession) -> int:
    """Badge count for the admin nav — open flags awaiting review."""
    return (
        await db.execute(
            select(func.count())
            .select_from(SuspiciousProfileFlag)
            .where(SuspiciousProfileFlag.status == "open")
        )
    ).scalar_one()
