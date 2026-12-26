"""Business logic for the settlement module.

Flow for svc_request_settlement:
  1. KYC gate (svc_require_kyc_verified)
  2. Ceremony ownership check
  3. IBAN presence check (snapshot taken from user record)
  4. No active pending settlement for this ceremony
  5. Collect unsettled paid gifts
  6. Minimum amount check (system_setting → fallback)
  7. Create Settlement + SettlementItems atomically

State transitions (admin-facing, handled by admin/settlement_mgmt):
  requested → processing → paid | failed
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.admin.audit.writer import record_admin_action
from operations.kyc.service import svc_require_kyc_verified

from .crud import (
    crud_create_settlement,
    crud_create_settlement_items,
    crud_get_balance,
    crud_get_settlement_by_id,
    crud_get_unsettled_paid_gifts,
    crud_list_settlements,
    crud_lock_host_for_settlement,
)
from .schema import (
    SettlementBalanceOut,
    SettlementDetailOut,
    SettlementListItem,
    SettlementListPageOut,
)

logger = logging.getLogger(__name__)

_DEFAULT_MIN_SETTLEMENT = (
    100_000  # fallback: 10,000 toman (system_setting: settlement.min_amount_rial)
)


# ──────────────────────────── helpers ────────────────────────────────────────


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    """Look up an integer system_setting with safe fallback."""
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        val = row["value"]
        return int(val) if isinstance(val, int) else int(str(val))
    except Exception as err:
        logger.debug("Could not read system_setting '%s' (using default): %s", key, err)
        return default


async def _get_ceremony_owned_by(db: AsyncSession, ceremony_id: int, host_user_id: int):
    from sqlalchemy import select

    from operations.ceremony.models import Ceremony

    stmt = select(
        Ceremony.id,
        Ceremony.host_user_id,
        Ceremony.status,
    ).where(
        Ceremony.id == ceremony_id,
        Ceremony.host_user_id == host_user_id,
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def _get_user_bank_info(db: AsyncSession, user_id: int):
    from sqlalchemy import select

    from operations.auth.models import User

    stmt = select(User.iban, User.bank_account_name).where(User.id == user_id)
    result = await db.execute(stmt)
    return result.mappings().first()


# ───────────────────────────── host services ─────────────────────────────────


async def svc_get_balance(
    db: AsyncSession,
    *,
    host_user_id: int,
    ceremony_id: int,
) -> SettlementBalanceOut:
    """Return available balance + pending info for a host's ceremony."""
    ceremony = await _get_ceremony_owned_by(db, ceremony_id, host_user_id)
    if ceremony is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    balance = await crud_get_balance(db, ceremony_id=ceremony_id, host_user_id=host_user_id)
    return SettlementBalanceOut(
        ceremony_id=ceremony_id,
        total_paid_amount=int(balance["total_paid_amount"]),
        already_settled_amount=int(balance["already_settled_amount"]),
        available_amount=int(balance["available_amount"]),
        pending_settlement_id=balance["pending_settlement_id"],
    )


async def svc_request_settlement(
    db: AsyncSession,
    *,
    host_user_id: int,
    ceremony_id: int,
) -> SettlementDetailOut:
    """Create a settlement withdrawal request.

    All gates must pass before any DB write:
      - KYC verified
      - ceremony owned by host
      - IBAN set on user profile
      - no active (requested|processing) settlement for this ceremony
      - at least one unsettled paid gift exists
      - total > minimum settlement amount
    """
    # 1. KYC gate — raises KYC_NOT_VERIFIED if not verified.
    await svc_require_kyc_verified(db, host_user_id)

    # 2. Ceremony ownership.
    ceremony = await _get_ceremony_owned_by(db, ceremony_id, host_user_id)
    if ceremony is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    # 3. IBAN required — snapshot at request time.
    user = await _get_user_bank_info(db, host_user_id)
    if not user or not user["iban"]:
        raise app_error(422, ErrorCode.SETTLEMENT_IBAN_REQUIRED)

    # 3.5 Serialise all settlement creation for this host (covers both the
    #     per-ceremony and wallet-level paths) so the check-then-insert below
    #     is race-free. A concurrent request blocks here until we commit.
    await crud_lock_host_for_settlement(db, host_user_id)

    # 4. No active pending settlement for this ceremony.
    balance = await crud_get_balance(db, ceremony_id=ceremony_id, host_user_id=host_user_id)
    if balance["pending_settlement_id"] is not None:
        raise app_error(409, ErrorCode.SETTLEMENT_PENDING_EXISTS)

    # 5. Collect unsettled paid gifts.
    gift_items = await crud_get_unsettled_paid_gifts(db, ceremony_id=ceremony_id)
    if not gift_items:
        raise app_error(422, ErrorCode.SETTLEMENT_NO_PAID_GIFTS)

    # 6. Minimum amount check.
    total = sum(int(g["amount"]) for g in gift_items)
    min_amount = await _read_int_setting(db, "settlement.min_amount_rial", _DEFAULT_MIN_SETTLEMENT)
    if total < min_amount:
        raise app_error(422, ErrorCode.SETTLEMENT_BALANCE_BELOW_MIN, min_amount=min_amount)

    # 7. Persist — Settlement row first, then items (FK dep).
    settlement_id = await crud_create_settlement(
        db,
        {
            "host_user_id": host_user_id,
            "ceremony_id": ceremony_id,
            "status": "requested",
            "amount": total,
            "iban_snapshot": str(user["iban"]),
            "bank_account_name_snapshot": (
                str(user["bank_account_name"]) if user["bank_account_name"] else None
            ),
        },
    )
    await crud_create_settlement_items(db, settlement_id, list(gift_items))

    logger.info(
        "Settlement requested: id=%s host=%s ceremony=%s amount=%s items=%s",
        settlement_id,
        host_user_id,
        ceremony_id,
        total,
        len(gift_items),
    )

    await record_admin_action(
        actor_user_id=host_user_id,
        actor_role="host",
        action="host.settlement.requested",
        resource_type="settlement",
        resource_id=settlement_id,
        metadata={
            "ceremony_id": ceremony_id,
            "amount": total,
            "gift_count": len(gift_items),
            "iban_snapshot": str(user["iban"]),
        },
    )

    row = await crud_get_settlement_by_id(db, settlement_id)
    return SettlementDetailOut(**dict(row))


async def svc_list_settlements(
    db: AsyncSession,
    *,
    host_user_id: int,
    ceremony_id: int | None,
    page: int,
    page_size: int,
) -> SettlementListPageOut:
    rows, total = await crud_list_settlements(
        db, host_user_id=host_user_id, ceremony_id=ceremony_id, page=page, page_size=page_size
    )
    return SettlementListPageOut(
        items=[SettlementListItem(**dict(row)) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def svc_get_settlement(
    db: AsyncSession,
    *,
    host_user_id: int,
    settlement_id: int,
) -> SettlementDetailOut:
    row = await crud_get_settlement_by_id(db, settlement_id)
    if row is None:
        raise app_error(404, ErrorCode.SETTLEMENT_NOT_FOUND)
    if int(row["host_user_id"]) != host_user_id:
        raise app_error(403, ErrorCode.SETTLEMENT_FORBIDDEN)
    return SettlementDetailOut(**dict(row))
