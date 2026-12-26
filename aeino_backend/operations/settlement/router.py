"""FastAPI router for the settlement module.

Endpoint surface (all require get_current_user):

  GET  /api/settlements/balance   — available balance for a ceremony
  POST /api/settlements/request   — create a withdrawal request
  GET  /api/settlements           — list host's settlements (optional ceremony filter)
  GET  /api/settlements/detail    — detail for one settlement
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut

from .schema import SettlementBalanceOut, SettlementDetailOut, SettlementListPageOut
from .service import (
    svc_get_balance,
    svc_get_settlement,
    svc_list_settlements,
    svc_request_settlement,
)

router = APIRouter(
    prefix="/api/settlements",
    tags=["settlements"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/balance", response_model=SettlementBalanceOut)
async def get_balance(
    ceremony_id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> SettlementBalanceOut:
    """Available withdrawal balance for a ceremony the host owns."""
    return await svc_get_balance(db, host_user_id=current_user.id, ceremony_id=ceremony_id)


@router.post(
    "/request",
    response_model=SettlementDetailOut,
    dependencies=[Depends(require_csrf)],
)
async def request_settlement(
    ceremony_id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> SettlementDetailOut:
    """Initiate a withdrawal request for all unsettled paid gifts in a ceremony.

    Requires: KYC verified, IBAN set, no active pending settlement, balance > min.
    """
    return await svc_request_settlement(db, host_user_id=current_user.id, ceremony_id=ceremony_id)


@router.get("", response_model=SettlementListPageOut)
async def list_settlements(
    ceremony_id: int | None = Query(None, gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> SettlementListPageOut:
    """List all settlements for the authenticated host, optionally filtered by ceremony."""
    return await svc_list_settlements(
        db, host_user_id=current_user.id, ceremony_id=ceremony_id, page=page, page_size=page_size
    )


@router.get("/detail", response_model=SettlementDetailOut)
async def get_settlement_detail(
    id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> SettlementDetailOut:
    """Detail view for a single settlement the host owns."""
    return await svc_get_settlement(db, host_user_id=current_user.id, settlement_id=id)
