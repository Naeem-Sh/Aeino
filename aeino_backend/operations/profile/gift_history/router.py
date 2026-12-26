"""FastAPI router for the gift-history-consent endpoints (ADR 0021)."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut

from .schema import DecideIn, RedactedCountOut, RevealIn, StatusOut
from .service import (
    svc_decide_consent,
    svc_get_redacted_count,
    svc_get_status,
    svc_reveal,
)

router = APIRouter(prefix="/api/profile/gift-history", tags=["profile-gift-history"])


@router.get("/status", response_model=StatusOut)
async def get_status(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> StatusOut:
    return await svc_get_status(db, user_id=current_user.id)


@router.get("/redacted-count", response_model=RedactedCountOut)
async def get_redacted_count(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> RedactedCountOut:
    count = await svc_get_redacted_count(db, user_id=current_user.id)
    return RedactedCountOut(count=count)


@router.post(
    "/consent",
    response_model=StatusOut,
    dependencies=[Depends(require_csrf)],
)
async def decide_consent(
    body: DecideIn,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> StatusOut:
    return await svc_decide_consent(db, user_id=current_user.id, body=body)


@router.post(
    "/reveal",
    response_model=StatusOut,
    dependencies=[Depends(require_csrf)],
)
async def reveal(
    body: RevealIn,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> StatusOut:
    return await svc_reveal(db, user_id=current_user.id, body=body)
