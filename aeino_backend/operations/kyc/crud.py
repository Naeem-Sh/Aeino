"""Database access layer for the KYC module."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.auth.models import User

from .models import KycRequest


async def crud_create_kyc_request(db: AsyncSession, data: dict) -> int:
    row = KycRequest(**data)
    db.add(row)
    await db.flush()
    return int(row.id)


async def crud_get_kyc_request(db: AsyncSession, request_id: int):
    stmt = select(KycRequest).where(KycRequest.id == request_id)
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row is None:
        return None
    return {
        "id": row.id,
        "user_id": row.user_id,
        "provider": row.provider,
        "provider_ref": row.provider_ref,
        "status": row.status,
        "rejection_reason": row.rejection_reason,
        "request_payload": row.request_payload,
        "webhook_payload": row.webhook_payload,
        "resolved_at": row.resolved_at,
        "created_at": row.created_at,
    }


async def crud_get_active_kyc_request_by_user(db: AsyncSession, user_id: int):
    """Return the most recent pending KycRequest for a user, or None."""
    stmt = (
        select(KycRequest)
        .where(KycRequest.user_id == user_id, KycRequest.status == "pending")
        .order_by(KycRequest.id.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row is None:
        return None
    return {"id": row.id, "provider": row.provider, "provider_ref": row.provider_ref}


async def crud_get_kyc_request_by_ref(db: AsyncSession, provider_ref: str):
    stmt = select(KycRequest).where(KycRequest.provider_ref == provider_ref).limit(1)
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row is None:
        return None
    return {
        "id": row.id,
        "user_id": row.user_id,
        "provider": row.provider,
        "provider_ref": row.provider_ref,
        "status": row.status,
    }


async def crud_resolve_kyc_request(
    db: AsyncSession,
    request_id: int,
    *,
    status: str,
    rejection_reason: str | None,
    webhook_payload: dict,
    resolved_at: datetime,
) -> None:
    await db.execute(
        update(KycRequest)
        .where(KycRequest.id == request_id)
        .values(
            status=status,
            rejection_reason=rejection_reason,
            webhook_payload=webhook_payload,
            resolved_at=resolved_at,
        )
    )


async def crud_set_user_kyc_verified(
    db: AsyncSession,
    user_id: int,
    *,
    provider_ref: str,
    verified_at: datetime,
) -> None:
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            kyc_status="verified",
            kyc_provider_ref=provider_ref,
            kyc_verified_at=verified_at,
        )
    )


async def crud_set_user_kyc_rejected(
    db: AsyncSession,
    user_id: int,
    *,
    provider_ref: str,
) -> None:
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            kyc_status="rejected",
            kyc_provider_ref=provider_ref,
        )
    )


async def crud_set_user_kyc_pending(
    db: AsyncSession,
    user_id: int,
) -> None:
    await db.execute(update(User).where(User.id == user_id).values(kyc_status="pending"))


async def crud_get_user_kyc_fields(db: AsyncSession, user_id: int):
    stmt = select(
        User.id,
        User.phone,
        User.full_name,
        User.national_id,
        User.birth_date,
        User.kyc_status,
        User.kyc_provider_ref,
        User.kyc_verified_at,
    ).where(User.id == user_id)
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_update_user_identity(
    db: AsyncSession,
    user_id: int,
    *,
    national_id: str,
    birth_date: object,
) -> None:
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(national_id=national_id, birth_date=birth_date)
    )
