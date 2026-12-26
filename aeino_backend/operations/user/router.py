"""FastAPI router for the user profile module."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut

from .schema import (
    IdentityInquireIn,
    IdentityInquireOut,
    IdentityVerifyIn,
    IdentityVerifyOut,
    UserProfileOut,
    UserProfileUpdate,
)
from .service import (
    svc_get_profile,
    svc_identity_inquire,
    svc_identity_verify,
    svc_update_profile,
)

router = APIRouter(prefix="/api/user", tags=["user"])


@router.get(
    "",
    response_model=UserProfileOut,
    dependencies=[Depends(get_current_user)],
)
async def get_profile(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> UserProfileOut:
    return await svc_get_profile(db, current_user.id)


@router.patch(
    "",
    response_model=UserProfileOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def update_profile(
    body: UserProfileUpdate,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> UserProfileOut:
    return await svc_update_profile(db, current_user.id, body)


# ─────────────── identity verification (profile-driven) ───────────────


@router.post(
    "/identity/inquire",
    response_model=IdentityInquireOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def identity_inquire(
    body: IdentityInquireIn,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> IdentityInquireOut:
    """Begin profile-driven host identity verification.

    Returns a simulated 6-digit code (MVP — replaced by SMS when the real
    NIO/ثبت احوال adapter lands). The frontend displays the code inline as
    part of the «استعلام از سایت ثبت احوال» simulation.
    """
    return await svc_identity_inquire(db, current_user.id, body)


@router.post(
    "/identity/verify",
    response_model=IdentityVerifyOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def identity_verify(
    body: IdentityVerifyIn,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> IdentityVerifyOut:
    """Complete profile-driven host identity verification.

    Accepts the 6-digit code from /inquire, validates against the Redis-
    stored copy, and on match flips ``host_identity_verified_at`` on the
    User row.
    """
    return await svc_identity_verify(db, current_user.id, body)
