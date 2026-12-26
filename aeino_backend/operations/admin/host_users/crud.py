"""CRUD layer for admin host-user management."""

from datetime import UTC, datetime

from sqlalchemy import exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.auth.models import User
from operations.bank_card.models import BankCard
from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.gift.models import Gift
from operations.gift.predicates import gift_is_gateway_paid

# A host counts as "bank-verified" once any of their bank cards has passed the
# central-bank SHEBA-owner inquiry (sheba_owner_verified_at IS NOT NULL). This is
# the operative verification gate for settlement (see wallet/service.py) — NOT
# user.kyc_status, which is a delegated/mock flow that never reaches "verified"
# in the current architecture.
_bank_verified_expr = exists().where(
    BankCard.user_id == User.id,
    BankCard.sheba_owner_verified_at.is_not(None),
)


async def crud_search_host_users(
    db: AsyncSession, q: str, page: int, page_size: int
) -> tuple[list[dict[str, object]], int]:
    offset = (page - 1) * page_size

    ceremony_count_sq = (
        select(func.count())
        .select_from(Ceremony)
        .where(Ceremony.host_user_id == User.id)
        .scalar_subquery()
    )

    base_stmt = select(
        User.id,
        User.phone,
        User.full_name,
        User.kyc_status,
        User.is_active,
        User.suspended_at,
        User.created_at,
        ceremony_count_sq.label("ceremony_count"),
        _bank_verified_expr.label("bank_verified"),
    )

    count_stmt = select(func.count()).select_from(User)

    if q:
        cond = (User.phone.ilike(f"%{q}%")) | (User.full_name.ilike(f"%{q}%"))
        base_stmt = base_stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        (
            await db.execute(
                base_stmt.order_by(User.created_at.desc()).offset(offset).limit(page_size)
            )
        )
        .mappings()
        .all()
    )

    return [dict(r) for r in rows], total


async def crud_get_host_user_detail(db: AsyncSession, user_id: int) -> dict[str, object] | None:
    user_row = (
        (
            await db.execute(
                select(
                    User.id,
                    User.phone,
                    User.full_name,
                    User.kyc_status,
                    User.is_active,
                    User.suspended_at,
                    User.suspended_reason,
                    User.national_id,
                    User.birth_date,
                    User.iban,
                    User.bank_account_name,
                    User.created_at,
                    _bank_verified_expr.label("bank_verified"),
                ).where(User.id == user_id)
            )
        )
        .mappings()
        .first()
    )

    if not user_row:
        return None

    d = dict(user_row)

    d["ceremony_count"] = (
        await db.execute(
            select(func.count()).select_from(Ceremony).where(Ceremony.host_user_id == user_id)
        )
    ).scalar_one()

    # As-payer stats are what this user actually paid through the gateway. A
    # host's own cash-gift records carry them as payer, but they paid nothing.
    d["gift_count_as_payer"] = (
        await db.execute(
            select(func.count())
            .select_from(Gift)
            .where(Gift.payer_user_id == user_id, gift_is_gateway_paid())
        )
    ).scalar_one()

    d["gift_total_paid_rial"] = (
        await db.execute(
            select(func.coalesce(func.sum(Gift.amount), 0))
            .select_from(Gift)
            .where(Gift.payer_user_id == user_id, gift_is_gateway_paid())
        )
    ).scalar_one()

    d["recent_ceremonies"] = list(
        (
            await db.execute(
                select(
                    Ceremony.id,
                    ceremony_display_name_expr().label("display_name"),
                    Ceremony.status,
                    Ceremony.event_date,
                    Ceremony.created_at,
                )
                .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
                .where(Ceremony.host_user_id == user_id)
                .order_by(Ceremony.created_at.desc())
                .limit(5)
            )
        )
        .mappings()
        .all()
    )

    return d


async def crud_suspend_user(db: AsyncSession, user_id: int, reason: str) -> bool:
    res = await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(suspended_at=datetime.now(UTC), suspended_reason=reason)
    )
    return bool(res.rowcount)


async def crud_unsuspend_user(db: AsyncSession, user_id: int) -> bool:
    res = await db.execute(
        update(User).where(User.id == user_id).values(suspended_at=None, suspended_reason=None)
    )
    return bool(res.rowcount)
