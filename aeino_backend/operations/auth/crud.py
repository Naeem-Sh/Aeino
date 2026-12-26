"""Database access layer for the auth module."""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import OtpRequest, User


async def get_user_by_phone(db: AsyncSession, phone: str):
    """Return id, phone, full_name, kyc_status, is_active, suspended_at for a phone."""
    stmt = select(
        User.id,
        User.phone,
        User.full_name,
        User.kyc_status,
        User.is_active,
        User.suspended_at,
    ).where(User.phone == phone)
    result = await db.execute(stmt)
    return result.mappings().first()


async def get_user_by_id(db: AsyncSession, user_id: int):
    """Return MeOut-shaped row for the given user id."""
    stmt = select(
        User.id,
        User.phone,
        User.full_name,
        User.kyc_status,
        User.host_identity_verified_at,
        User.suspended_at,
    ).where(User.id == user_id)
    result = await db.execute(stmt)
    return result.mappings().first()


async def create_user(db: AsyncSession, phone: str) -> int:
    """Insert a new user row and return its id."""
    user = User(phone=phone)
    db.add(user)
    await db.flush()
    return user.id


async def get_active_otp(db: AsyncSession, phone: str, now: datetime):
    """Return the newest unexpired, unused OTP for the given phone."""
    stmt = (
        select(OtpRequest.id, OtpRequest.code_hash, OtpRequest.attempts, OtpRequest.expires_at)
        .where(OtpRequest.phone == phone)
        .where(OtpRequest.expires_at > now)
        .where(OtpRequest.used_at.is_(None))
        .order_by(OtpRequest.id.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def count_otp_requests_since(db: AsyncSession, phone: str, since: datetime) -> int:
    """Count how many OTP requests this phone has made since the given timestamp."""
    stmt = (
        select(func.count())
        .select_from(OtpRequest)
        .where(OtpRequest.phone == phone)
        .where(OtpRequest.created_at >= since)
    )
    result = await db.execute(stmt)
    return result.scalar_one()


async def create_otp_request(
    db: AsyncSession, phone: str, code_hash: str, expires_at: datetime
) -> None:
    """Insert a new OTP request row."""
    otp = OtpRequest(phone=phone, code_hash=code_hash, expires_at=expires_at)
    db.add(otp)


async def increment_otp_attempts(db: AsyncSession, otp_id: int) -> None:
    """Increment the attempts counter on an OTP request."""
    await db.execute(
        update(OtpRequest).where(OtpRequest.id == otp_id).values(attempts=OtpRequest.attempts + 1)
    )


async def mark_otp_used(db: AsyncSession, otp_id: int, now: datetime) -> None:
    """Mark an OTP request as consumed."""
    await db.execute(update(OtpRequest).where(OtpRequest.id == otp_id).values(used_at=now))


async def update_user_full_name(db: AsyncSession, user_id: int, full_name: str) -> None:
    """Set the full_name on an existing user row."""
    await db.execute(update(User).where(User.id == user_id).values(full_name=full_name))


async def link_orphan_gifts_to_user(db: AsyncSession, *, user_id: int, phone: str) -> list[int]:
    """Attach orphan gifts (``payer_user_id IS NULL`` with the same phone)
    to the supplied user. Returns the list of linked gift ids.

    See ADR 0021 § P1 eager linkage. The query is local to ``auth`` so it
    does not depend on the gift module being importable from this file —
    the gift table name is hard-coded.
    """
    from sqlalchemy import text

    stmt = text(
        """
        UPDATE gifts
           SET payer_user_id = :uid
         WHERE payer_phone   = :phone
           AND payer_user_id IS NULL
        RETURNING id
        """
    )
    result = await db.execute(stmt, {"uid": user_id, "phone": phone})
    return [int(row[0]) for row in result.fetchall()]
