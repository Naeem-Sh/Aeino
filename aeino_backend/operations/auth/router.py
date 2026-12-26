"""Auth router — public endpoints (no get_current_user guard)."""

import logging
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Header, Request, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from errors import ErrorCode, app_error
from net_utils import client_ip
from redis_cache import get_session_redis
from settings import settings

from .dependencies import get_current_user, require_csrf
from .schema import (
    MeOut,
    MobileVerifyOtpOut,
    RequestOtpIn,
    RequestOtpOut,
    StepUpOtpRequestOut,
    StepUpOtpVerifyIn,
    StepUpOtpVerifyOut,
    UpdateMeIn,
    VerifyOtpIn,
    VerifyOtpOut,
)
from .service import mobile_logout_by_token, mobile_verify_otp, request_otp, update_me, verify_otp
from .session import delete_session, get_session
from .stepup import svc_stepup_request, svc_stepup_verify

router = APIRouter()
logger = logging.getLogger(__name__)

_SESSION_MAX_AGE = settings.host_session_lifetime_days * 86400


def _session_cookie_opts() -> dict[str, object]:
    return {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": "lax",
        "max_age": _SESSION_MAX_AGE,
        "path": "/",
    }


def _csrf_cookie_opts() -> dict[str, object]:
    return {
        "httponly": False,  # must be JS-readable for double-submit
        "secure": settings.cookie_secure,
        "samesite": "strict",
        "max_age": _SESSION_MAX_AGE,
        "path": "/",
    }


@router.post("/request-otp", response_model=RequestOtpOut)
async def request_otp_endpoint(
    body: RequestOtpIn,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
) -> RequestOtpOut:
    """Send a 6-digit OTP to the given phone number."""
    return await request_otp(db, redis, body.phone)


@router.post("/verify-otp", response_model=VerifyOtpOut)
async def verify_otp_endpoint(
    body: VerifyOtpIn,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
) -> VerifyOtpOut:
    """Verify the OTP, create a session, and set httpOnly + CSRF cookies."""
    out, sid, csrf_secret = await verify_otp(
        db,
        redis,
        body.phone,
        body.code,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    response.set_cookie("aeino_pub", sid, **_session_cookie_opts())
    response.set_cookie("aeino_pub_csrf", csrf_secret, **_csrf_cookie_opts())
    # Also surface csrf in the body so mobile clients that cannot read Set-Cookie
    # (iOS/Android runtimes may filter it) can obtain the token without a native
    # cookie library. Web clients ignore this field — they use the cookie.
    return VerifyOtpOut(full_name=out.full_name, csrf=csrf_secret)


@router.get("/me", response_model=MeOut)
async def me_endpoint(
    current_user: Annotated[MeOut, Depends(get_current_user)],
) -> MeOut:
    """Return the currently authenticated user's profile."""
    return current_user


@router.patch("/me", response_model=MeOut, dependencies=[Depends(require_csrf)])
async def update_me_endpoint(
    body: UpdateMeIn,
    current_user: Annotated[MeOut, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> MeOut:
    """Update the authenticated user's full name.

    Name-lock: once the host has registered a bank card, the name is frozen to
    keep the name↔bank identity binding stable. Enforced here AND on
    PATCH /api/user so neither path can bypass it via a direct API call.
    """
    if body.full_name != (current_user.full_name or ""):
        from operations.bank_card.crud import crud_user_card_count

        if await crud_user_card_count(db, current_user.id) > 0:
            raise app_error(403, ErrorCode.PROFILE_NAME_LOCKED)
    return await update_me(db, current_user.id, body)


@router.post(
    "/step-up/request-otp",
    response_model=StepUpOtpRequestOut,
    dependencies=[Depends(require_csrf)],
)
async def stepup_request_otp_endpoint(
    current_user: Annotated[MeOut, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> StepUpOtpRequestOut:
    """Send a fresh step-up OTP to the current user's phone.

    Required immediately before a sensitive profile action (civil-registry
    identity verification, bank card registration) — see
    ``operations.auth.stepup`` for the threat model.
    """
    return await svc_stepup_request(db, current_user)


@router.post(
    "/step-up/verify-otp",
    response_model=StepUpOtpVerifyOut,
    dependencies=[Depends(require_csrf)],
)
async def stepup_verify_otp_endpoint(
    body: StepUpOtpVerifyIn,
    current_user: Annotated[MeOut, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> StepUpOtpVerifyOut:
    """Verify the step-up OTP and set the single-use verified flag.

    The flag is consumed by the next call to a gated endpoint
    (``POST /user/identity/inquire`` or ``POST /bank-cards``).
    """
    return await svc_stepup_verify(db, current_user, body.code)


@router.post("/logout", response_model=dict[str, str])
async def logout_endpoint(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
    aeino_pub: str | None = Cookie(default=None),
) -> dict[str, str]:
    """Destroy the session and clear auth cookies."""
    if aeino_pub:
        session = await get_session(redis, aeino_pub)
        user_id = int(str(session["user_id"])) if session else None
        await delete_session(redis, aeino_pub, user_id)
        if user_id is not None:
            try:
                from operations.admin.audit.writer import write_login_event

                await write_login_event(
                    user_id=user_id,
                    event_type="host.logout",
                    success=True,
                    ip=client_ip(request),
                    user_agent=request.headers.get("user-agent"),
                )
            except Exception as err:
                logger.warning("login_event_write_failed event=host.logout: %s", err)
    response.delete_cookie("aeino_pub", path="/")
    response.delete_cookie("aeino_pub_csrf", path="/")
    return {"message": "ok"}


@router.post("/mobile/verify-otp", response_model=MobileVerifyOtpOut)
async def mobile_verify_otp_endpoint(
    body: VerifyOtpIn,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
) -> MobileVerifyOtpOut:
    """Verify OTP for mobile clients and return a bearer token (no cookies set)."""
    return await mobile_verify_otp(
        db,
        redis,
        body.phone,
        body.code,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/mobile/logout", response_model=dict[str, str])
async def mobile_logout_endpoint(
    request: Request,
    current_user: Annotated[MeOut, Depends(get_current_user)],
    redis: Annotated[Redis, Depends(get_session_redis)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict[str, str]:
    """Revoke the caller's mobile bearer token."""
    if authorization and authorization.startswith("Bearer "):
        raw_token = authorization[7:].strip()
        await mobile_logout_by_token(redis, raw_token, current_user.id)
    try:
        from operations.admin.audit.writer import write_login_event

        await write_login_event(
            user_id=current_user.id,
            event_type="host.logout",
            success=True,
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
            metadata={"channel": "mobile"},
        )
    except Exception as err:
        logger.warning("login_event_write_failed event=host.logout channel=mobile: %s", err)
    return {"message": "ok"}


if settings.environment == "dev":
    from operations.notification.sms.mock import get_mock_inbox

    @router.get("/dev/otp-inbox", response_model=list[dict[str, str]])
    async def dev_otp_inbox() -> list[dict[str, str]]:
        """Dev-only: return all OTPs sent via MockSmsProvider."""
        return get_mock_inbox()

    @router.get("/dev/db-ping", response_model=dict[str, object])
    async def dev_db_ping(
        db: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> dict[str, object]:
        """Dev-only: verify DB connectivity by counting users."""
        from sqlalchemy import text

        result = await db.execute(
            text("SELECT count(*) FROM users")
        )  # orm2: ignore — static literal, no user input
        count = result.scalar_one()
        return {"db": "ok", "user_count": count}
