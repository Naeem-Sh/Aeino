"""KYC router — /api/kyc/* and /api/_mock/kyc/* (dev only).

Surface layout:
  Protected (host must be logged in):
    POST /api/kyc/initiate    — start KYC verification
    GET  /api/kyc/status      — read current KYC status

  Public (called by the payment partner):
    POST /api/kyc/webhook     — partner notifies of KYC outcome

  Dev / mock only (disabled when kyc_provider != 'mock'):
    GET  /api/_mock/kyc/resolve — simulate partner approval or rejection
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut
from settings import settings

from .schema import KycInitiateIn, KycInitiateOut, KycStatusOut, MockKycResolveOut
from .service import (
    svc_get_kyc_status,
    svc_handle_kyc_webhook,
    svc_initiate_kyc,
    svc_mock_resolve,
)

# ──────────────────────────── protected routes ────────────────────────────────

router = APIRouter(
    prefix="/api/kyc",
    tags=["kyc"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/initiate", response_model=KycInitiateOut, dependencies=[Depends(require_csrf)])
async def initiate_kyc(
    body: KycInitiateIn,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[MeOut, Depends(get_current_user)],
) -> KycInitiateOut:
    return await svc_initiate_kyc(db, current_user.id, body)


@router.get("/status", response_model=KycStatusOut)
async def get_kyc_status(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[MeOut, Depends(get_current_user)],
) -> KycStatusOut:
    return await svc_get_kyc_status(db, current_user.id)


# ──────────────────────────── public webhook ──────────────────────────────────

webhook_router = APIRouter(prefix="/api/kyc", tags=["kyc.webhook"])


@webhook_router.post(
    "/webhook", status_code=200, response_model=dict[str, str]
)  # cg: ignore  # c2: ignore — partner callback, HMAC-verified inside adapter
async def kyc_webhook(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, str]:
    """Receive a KYC outcome notification from the payment partner.

    The adapter is responsible for signature verification. We read the raw
    body here so adapters that sign over the raw bytes can validate correctly.
    """
    raw_body = await request.body()
    raw_json: dict[str, Any] = await request.json()
    headers = dict(request.headers)

    await svc_handle_kyc_webhook(db, raw_body, headers, raw_json)
    return {"status": "ok"}


# ──────────────────────────── mock dev endpoint ───────────────────────────────

mock_router = APIRouter(prefix="/api/_mock/kyc", tags=["kyc.mock"])


@mock_router.get("/resolve", response_model=MockKycResolveOut)
async def mock_resolve_kyc(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    ref: Annotated[str, Query(..., description="provider_ref from initiate response")],
    action: Annotated[str, Query(..., pattern="^(approve|reject)$")] = "approve",
) -> MockKycResolveOut:
    """Dev-only: simulate the payment partner calling our KYC webhook.

    Returns 404 when kyc_provider != 'mock' in settings.
    """
    return await svc_mock_resolve(db, provider_ref=ref, action=action)


def build_kyc_routers() -> list[APIRouter]:
    """Return all KYC-related routers. Called from main.py."""
    routers: list[APIRouter] = [router, webhook_router]
    if settings.environment in ("dev", "staging") and settings.kyc_provider == "mock":
        routers.append(mock_router)
    return routers
