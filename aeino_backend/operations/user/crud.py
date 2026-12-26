"""Database access layer for the user profile module."""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.auth.models import User


async def crud_get_profile(db: AsyncSession, user_id: int):
    stmt = select(
        User.id,
        User.phone,
        User.full_name,
        User.kyc_status,
        User.iban,
        User.bank_account_name,
        User.national_id,
        User.birth_date,
        User.host_identity_verified_at,
        User.created_at,
    ).where(User.id == user_id)
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_update_profile(db: AsyncSession, user_id: int, data: dict) -> None:
    if not data:
        return
    await db.execute(update(User).where(User.id == user_id).values(**data))


async def crud_count_users_with_national_id(
    db: AsyncSession, national_id: str, exclude_user_id: int
) -> int:
    """Count users (other than ``exclude_user_id``) holding this national_id."""
    from sqlalchemy import func

    stmt = (
        select(func.count(User.id))
        .where(User.national_id == national_id)
        .where(User.id != exclude_user_id)
    )
    return int((await db.execute(stmt)).scalar_one())


async def crud_set_identity_verified(
    db: AsyncSession,
    user_id: int,
    *,
    national_id: str,
    birth_date,
    verified_at,
) -> None:
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            national_id=national_id,
            birth_date=birth_date,
            host_identity_verified_at=verified_at,
        )
    )
