"""Database access layer for the payment module.

All functions return mappings (per CLAUDE.md). No return type hints on CRUD
helpers. Specific columns selected; never SELECT *.
"""

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import PaymentTransaction

_BASE_COLUMNS = (
    PaymentTransaction.id,
    PaymentTransaction.purpose,
    PaymentTransaction.gift_id,
    PaymentTransaction.ceremony_id,
    PaymentTransaction.gateway,
    PaymentTransaction.gateway_authority,
    PaymentTransaction.gateway_ref_id,
    PaymentTransaction.amount,
    PaymentTransaction.idempotency_key,
    PaymentTransaction.status,
    PaymentTransaction.verified_at,
    PaymentTransaction.created_at,
)


async def crud_get_by_idempotency_key(db: AsyncSession, key: str):
    stmt = select(*_BASE_COLUMNS).where(PaymentTransaction.idempotency_key == key)
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_by_authority(db: AsyncSession, authority: str):
    stmt = select(*_BASE_COLUMNS).where(PaymentTransaction.gateway_authority == authority)
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_by_id(db: AsyncSession, transaction_id: int):
    stmt = select(*_BASE_COLUMNS).where(PaymentTransaction.id == transaction_id)
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_create_transaction(
    db: AsyncSession,
    *,
    purpose: str,
    gift_id: int | None,
    ceremony_id: int | None,
    gateway: str,
    gateway_authority: str,
    amount: int,
    idempotency_key: str,
    status: str,
    request_payload: dict[str, object],
    response_payload: dict[str, object],
) -> int:
    obj = PaymentTransaction(
        purpose=purpose,
        gift_id=gift_id,
        ceremony_id=ceremony_id,
        gateway=gateway,
        gateway_authority=gateway_authority,
        amount=amount,
        idempotency_key=idempotency_key,
        status=status,
        request_payload=request_payload,
        response_payload=response_payload,
    )
    db.add(obj)
    await db.flush()
    return obj.id


async def crud_set_authority(
    db: AsyncSession,
    transaction_id: int,
    authority: str,
    response_payload: dict[str, object],
) -> None:
    await db.execute(
        update(PaymentTransaction)
        .where(PaymentTransaction.id == transaction_id)
        .values(
            gateway_authority=authority,
            status="redirected",
            response_payload=response_payload,
        )
    )


async def crud_mark_verified(
    db: AsyncSession,
    transaction_id: int,
    gateway_ref_id: str,
    response_payload: dict[str, object],
) -> None:
    await db.execute(
        update(PaymentTransaction)
        .where(PaymentTransaction.id == transaction_id)
        .values(
            status="verified",
            gateway_ref_id=gateway_ref_id,
            verified_at=datetime.now(UTC),
            response_payload=response_payload,
        )
    )


async def crud_mark_failed(
    db: AsyncSession,
    transaction_id: int,
    response_payload: dict[str, object],
) -> None:
    await db.execute(
        update(PaymentTransaction)
        .where(PaymentTransaction.id == transaction_id)
        .values(status="failed", response_payload=response_payload)
    )
