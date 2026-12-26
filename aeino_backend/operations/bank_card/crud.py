"""Database access layer for the BankCard module.

All functions return mappings (per CLAUDE.md). No return type hints.
"""

from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update  # func used in crud_user_card_count
from sqlalchemy.ext.asyncio import AsyncSession

from .models import BankCard


async def crud_create_bank_card(db: AsyncSession, data: dict[str, object]) -> int:
    obj = BankCard(**data)
    db.add(obj)
    await db.flush()
    return obj.id


async def crud_get_card(db: AsyncSession, card_id: int, user_id: int):
    stmt = (
        select(
            BankCard.id,
            BankCard.user_id,
            BankCard.card_last_4,
            BankCard.sheba_encrypted,
            BankCard.holder_name,
            BankCard.is_default,
            BankCard.verified_at,
            BankCard.sheba_owner_verified_at,
        )
        .where(BankCard.id == card_id)
        .where(BankCard.user_id == user_id)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_default_for_user(db: AsyncSession, user_id: int):
    stmt = (
        select(BankCard.id, BankCard.is_default)
        .where(BankCard.user_id == user_id)
        .where(BankCard.is_default.is_(True))
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_set_sheba_owner_verified(db: AsyncSession, card_id: int, user_id: int) -> None:
    await db.execute(
        update(BankCard)
        .where(BankCard.id == card_id)
        .where(BankCard.user_id == user_id)
        .values(sheba_owner_verified_at=datetime.now(UTC))
    )


async def crud_user_card_count(db: AsyncSession, user_id: int) -> int:
    stmt = select(func.count(BankCard.id)).where(BankCard.user_id == user_id)
    result = await db.execute(stmt)
    return int(result.scalar_one() or 0)


async def crud_list_user_cards(db: AsyncSession, user_id: int):
    stmt = (
        select(
            BankCard.id,
            BankCard.card_last_4,
            BankCard.sheba_encrypted,
            BankCard.holder_name,
            BankCard.is_default,
            BankCard.verified_at,
            BankCard.sheba_owner_verified_at,
        )
        .where(BankCard.user_id == user_id)
        .order_by(BankCard.is_default.desc(), BankCard.id.asc())
    )
    result = await db.execute(stmt)
    return result.mappings().all()


async def crud_delete_card(db: AsyncSession, card_id: int, user_id: int) -> bool:
    """Delete a card owned by the user.

    Returns True on success; False when the card doesn't exist or is owned
    by a different user (no rows deleted).
    """
    result = await db.execute(
        delete(BankCard).where(BankCard.id == card_id).where(BankCard.user_id == user_id)
    )
    return (result.rowcount or 0) > 0


async def crud_set_default(db: AsyncSession, card_id: int, user_id: int) -> None:
    await db.execute(update(BankCard).where(BankCard.user_id == user_id).values(is_default=False))
    await db.execute(
        update(BankCard)
        .where(BankCard.id == card_id)
        .where(BankCard.user_id == user_id)
        .values(is_default=True)
    )
