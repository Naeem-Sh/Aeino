"""Bank card management endpoints.

Hosts use these to manage saved bank cards reusable across ceremony registrations.
All endpoints require authentication; cards are scoped to the current user.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from errors import ErrorCode, app_error
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut
from operations.auth.stepup import require_stepup_otp
from operations.auth.utils import is_valid_card_pan, is_valid_iban_ir
from security import decrypt_sheba, encrypt_sheba

from .crud import (
    crud_create_bank_card,
    crud_delete_card,
    crud_get_card,
    crud_list_user_cards,
    crud_set_default,
    crud_user_card_count,
)
from .schema import BankCardCreate, BankCardListItem, BankCardListOut, _mask_sheba

router = APIRouter(
    prefix="/api/bank-cards",
    tags=["bank-cards"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=BankCardListOut)
async def list_bank_cards(
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> BankCardListOut:
    rows = await crud_list_user_cards(db, current_user.id)
    cards = [
        BankCardListItem(
            id=int(r["id"]),
            card_last_4=str(r["card_last_4"]),
            sheba_masked=_mask_sheba(decrypt_sheba(str(r["sheba_encrypted"]))),
            holder_name=str(r["holder_name"]),
            is_default=bool(r["is_default"]),
            verified_at=r["verified_at"],
            sheba_owner_verified_at=r["sheba_owner_verified_at"],
        )
        for r in rows
    ]
    return BankCardListOut(cards=cards)


@router.post(
    "", response_model=BankCardListItem, status_code=201, dependencies=[Depends(require_csrf)]
)
async def add_bank_card(
    payload: BankCardCreate,
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> BankCardListItem:
    # Gate 1: a fresh step-up OTP is required immediately before registering a
    # bank card (operations.auth.stepup) — proves the current session holder
    # still controls the phone. Enforced server-side, single-use.
    await require_stepup_otp(current_user.id)

    # Gate 2: civil-registry (ثبت احوال / Shahkar) identity must be verified
    # BEFORE any bank card can be registered. Enforced server-side so a direct
    # API call can't skip the identity step (the frontend button stays enabled
    # and only shows a message).
    if current_user.host_identity_verified_at is None:
        raise app_error(403, ErrorCode.HOST_IDENTITY_NOT_VERIFIED)

    if not is_valid_card_pan(payload.card_pan):
        raise app_error(400, ErrorCode.BANK_CARD_INVALID_CARD)
    if not is_valid_iban_ir(payload.sheba):
        raise app_error(400, ErrorCode.BANK_CARD_INVALID_SHEBA)

    # Holder name is NOT enforced against the profile at creation time. Before
    # withdrawal, any holder name is allowed — the real ownership check happens
    # at withdrawal via admin central-bank inquiry (sheba_owner_verified_at).
    from datetime import UTC, datetime

    existing_count = await crud_user_card_count(db, current_user.id)
    card_id = await crud_create_bank_card(
        db,
        {
            "user_id": current_user.id,
            "card_last_4": payload.card_pan[-4:],
            "sheba_encrypted": encrypt_sheba(payload.sheba),
            "holder_name": payload.holder_name,
            "is_default": existing_count == 0,
            # Format passed → verified_at stamped. Ownership (sheba_owner_verified_at)
            # stays NULL = "pending admin/central-bank approval"; it is the sole
            # withdrawal gate and can only be stamped by an admin.
            "verified_at": datetime.now(UTC),
            "sheba_owner_verified_at": None,
        },
    )
    await db.commit()

    row = await crud_get_card(db, card_id, current_user.id)
    if row is None:
        raise app_error(500, ErrorCode.INTERNAL)
    return BankCardListItem(
        id=int(row["id"]),
        card_last_4=str(row["card_last_4"]),
        sheba_masked=_mask_sheba(decrypt_sheba(str(row["sheba_encrypted"]))),
        holder_name=str(row["holder_name"]),
        is_default=bool(row["is_default"]),
        verified_at=row["verified_at"],
        sheba_owner_verified_at=row["sheba_owner_verified_at"],
    )


@router.delete(
    "/{card_id}", response_model=None, status_code=204, dependencies=[Depends(require_csrf)]
)
async def delete_bank_card(
    card_id: int,
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> None:
    row = await crud_get_card(db, card_id, current_user.id)
    if row is None:
        raise app_error(404, ErrorCode.BANK_CARD_NOT_FOUND)

    deleted = await crud_delete_card(db, card_id, current_user.id)
    if not deleted:
        raise app_error(404, ErrorCode.BANK_CARD_NOT_FOUND)  # deleted between check and delete
    await db.commit()


@router.patch(
    "/{card_id}/set-default",
    response_model=None,
    status_code=204,
    dependencies=[Depends(require_csrf)],
)
async def set_default_bank_card(
    card_id: int,
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> None:
    row = await crud_get_card(db, card_id, current_user.id)
    if row is None:
        raise app_error(404, ErrorCode.BANK_CARD_NOT_FOUND)

    await crud_set_default(db, card_id, current_user.id)
    await db.commit()
