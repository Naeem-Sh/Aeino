"""FastAPI router for the wallet module.

Endpoint surface (all require get_current_user):

  GET /api/wallet/balance       — cross-ceremony balance (cached 30s)
  GET /api/wallet/transactions  — paginated unified ledger
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut

from .schema import WalletBalanceOut, WalletTransactionsOut, WalletWithdrawOut
from .service import svc_get_wallet_balance, svc_list_wallet_transactions, svc_wallet_withdraw

router = APIRouter(
    prefix="/api/wallet",
    tags=["wallet"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/balance", response_model=WalletBalanceOut)
async def get_wallet_balance(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> WalletBalanceOut:
    """Cross-ceremony wallet balance for the authenticated host."""
    return await svc_get_wallet_balance(db, user_id=current_user.id)


@router.post(
    "/withdraw",
    response_model=WalletWithdrawOut,
    dependencies=[Depends(require_csrf)],
)
async def wallet_withdraw(
    bank_card_id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> WalletWithdrawOut:
    """Request a wallet-level withdrawal to a profile-managed bank card.

    Withdraws all unsettled paid gifts across ALL host ceremonies into a single
    settlement targeting the specified bank card. Requires KYC verified + card
    format-verified. Only one wallet-level settlement may be in-flight at a time.
    """

    return await svc_wallet_withdraw(db, user_id=current_user.id, bank_card_id=bank_card_id)


@router.get("/transactions", response_model=WalletTransactionsOut)
async def list_wallet_transactions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> WalletTransactionsOut:
    """Paginated unified transaction ledger: ceremony collections + settlement withdrawals."""
    return await svc_list_wallet_transactions(
        db, user_id=current_user.id, page=page, page_size=page_size
    )
