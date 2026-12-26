"""CRUD layer for admin auth — operates on the admin_users table (ADR 0039)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AdminInvitation, AdminUser


async def get_admin_by_email(db: AsyncSession, email: str) -> dict[str, object] | None:
    stmt = select(
        AdminUser.id,
        AdminUser.email,
        AdminUser.full_name,
        AdminUser.role,
        AdminUser.is_active,
        AdminUser.suspended_at,
        AdminUser.password_hash,
        AdminUser.force_password_change,
        AdminUser.totp_secret_encrypted,
        AdminUser.totp_enabled_at,
        AdminUser.force_totp_enroll,
        AdminUser.totp_failed_attempts,
        AdminUser.totp_locked_until,
        AdminUser.admin_failed_logins,
        AdminUser.admin_login_locked_until,
        AdminUser.last_login_ip,
    ).where(AdminUser.email == email.lower())
    result = await db.execute(stmt)
    row = result.mappings().first()
    return dict(row) if row else None


async def get_admin_by_id(db: AsyncSession, user_id: int) -> dict[str, object] | None:
    stmt = select(
        AdminUser.id,
        AdminUser.email,
        AdminUser.full_name,
        AdminUser.role,
        AdminUser.is_active,
        AdminUser.suspended_at,
        AdminUser.totp_secret_encrypted,
        AdminUser.totp_enabled_at,
        AdminUser.totp_locked_until,
        AdminUser.force_password_change,
        AdminUser.force_totp_enroll,
    ).where(AdminUser.id == user_id)
    result = await db.execute(stmt)
    row = result.mappings().first()
    return dict(row) if row else None


async def increment_failed_login(db: AsyncSession, user_id: int, lock_threshold: int) -> int:
    """Atomically increment admin_failed_logins. Returns the new count."""
    stmt = (
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(admin_failed_logins=AdminUser.admin_failed_logins + 1)
        .returning(AdminUser.admin_failed_logins)
    )
    result = await db.execute(stmt)
    count = int(result.scalar_one())
    if count >= lock_threshold:
        await db.execute(
            update(AdminUser)
            .where(AdminUser.id == user_id)
            .values(admin_login_locked_until=datetime.now(UTC) + timedelta(minutes=30))
        )
    return count


async def reset_failed_login(db: AsyncSession, user_id: int, ip: str) -> None:
    await db.execute(
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(
            admin_failed_logins=0,
            admin_login_locked_until=None,
            last_login_at=datetime.now(UTC),
            last_login_ip=ip,
        )
    )


async def increment_totp_failure(db: AsyncSession, user_id: int, lock_threshold: int = 5) -> int:
    stmt = (
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(totp_failed_attempts=AdminUser.totp_failed_attempts + 1)
        .returning(AdminUser.totp_failed_attempts)
    )
    result = await db.execute(stmt)
    count = int(result.scalar_one())
    if count >= lock_threshold:
        await db.execute(
            update(AdminUser)
            .where(AdminUser.id == user_id)
            .values(totp_locked_until=datetime.now(UTC) + timedelta(minutes=15))
        )
    return count


async def reset_totp_failure(db: AsyncSession, user_id: int) -> None:
    await db.execute(
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(totp_failed_attempts=0, totp_locked_until=None)
    )


async def set_totp_secret(
    db: AsyncSession,
    user_id: int,
    encrypted_secret: str,
    recovery_codes_blob: str,
) -> None:
    """Persist a freshly generated secret. Does NOT mark TOTP enabled yet —
    that only happens once the first code is verified (see `enable_totp`),
    so a login flow that starts enrollment but never confirms it correctly
    keeps asking for enrollment on the next attempt instead of silently
    treating the account as protected.
    """
    await db.execute(
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(
            totp_secret_encrypted=encrypted_secret,
            totp_enabled_at=None,
            totp_recovery_codes=recovery_codes_blob,
            force_totp_enroll=False,
        )
    )


async def enable_totp(db: AsyncSession, user_id: int) -> None:
    """Mark TOTP enabled after the first code has verified successfully."""
    await db.execute(
        update(AdminUser).where(AdminUser.id == user_id).values(totp_enabled_at=datetime.now(UTC))
    )


async def set_new_password(db: AsyncSession, user_id: int, new_password_hash: str) -> None:
    await db.execute(
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(password_hash=new_password_hash, force_password_change=False)
    )


# ─────────────── Invitation tokens ───────────────


async def insert_invitation(
    db: AsyncSession,
    user_id: int,
    token_hash: str,
    invited_by: int,
    expires_in_hours: int = 48,
) -> None:
    db.add(
        AdminInvitation(
            user_id=user_id,
            token_hash=token_hash,
            invited_by_user_id=invited_by,
            expires_at=datetime.now(UTC) + timedelta(hours=expires_in_hours),
        )
    )


async def consume_invitation(db: AsyncSession, token_hash: str) -> dict[str, object] | None:
    stmt = select(
        AdminInvitation.id,
        AdminInvitation.user_id,
        AdminInvitation.expires_at,
        AdminInvitation.consumed_at,
    ).where(
        AdminInvitation.token_hash == token_hash
    )  # st2: ignore — SQLAlchemy WHERE clause, not Python ==
    result = await db.execute(stmt)
    row = result.mappings().first()
    if not row:
        return None
    if row["consumed_at"] is not None:
        return None
    if row["expires_at"] < datetime.now(UTC):
        return None
    await db.execute(
        update(AdminInvitation)
        .where(AdminInvitation.id == row["id"])
        .values(consumed_at=datetime.now(UTC))
    )
    return dict(row)
