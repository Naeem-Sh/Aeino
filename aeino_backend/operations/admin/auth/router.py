"""Admin auth router — /api/admin/auth/*."""

import logging
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from net_utils import client_ip
from operations.admin.shared_schemas import MessageOkOut, UserIdOut
from redis_cache import get_session_redis
from settings import settings

from .dependencies import _client_ip, get_admin_user, require_admin_csrf
from .schema import (
    AdminActivateIn,
    AdminChangePasswordIn,
    AdminLoginStep1In,
    AdminLoginStep1Out,
    AdminLoginStep2In,
    AdminLoginStep2Out,
    AdminLoginTotpEnrollFinishIn,
    AdminLoginTotpEnrollStartIn,
    AdminMeOut,
    AdminTotpEnrollConfirmIn,
    AdminTotpEnrollStartOut,
)
from .service import (
    svc_activate,
    svc_change_password,
    svc_confirm_totp_enroll,
    svc_login_step1,
    svc_login_step2,
    svc_login_totp_enroll_finish,
    svc_login_totp_enroll_start,
    svc_start_totp_enroll,
)
from .session import delete_admin_session, get_admin_session

router = APIRouter(prefix="/api/admin/auth", tags=["admin.auth"])
logger = logging.getLogger(__name__)

_SESSION_TTL = settings.admin_session_lifetime_hours * 3600


def _admin_cookie_opts() -> dict[str, object]:
    return {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": "lax",
        "max_age": _SESSION_TTL,
        "path": "/",
    }


def _admin_csrf_cookie_opts() -> dict[str, object]:
    return {
        "httponly": False,
        "secure": settings.cookie_secure,
        "samesite": "strict",
        "max_age": _SESSION_TTL,
        "path": "/",
    }


@router.post("/login", response_model=AdminLoginStep1Out)
async def admin_login_step1(
    body: AdminLoginStep1In,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
) -> AdminLoginStep1Out:
    """Step 1 — email + password. Returns a pre-auth token for the TOTP step."""
    return await svc_login_step1(
        db,
        redis,
        body.email,
        body.password,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/login/totp", response_model=AdminLoginStep2Out)
async def admin_login_step2(
    body: AdminLoginStep2In,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
) -> AdminLoginStep2Out:
    """Step 2 — verify TOTP, set session cookie, return admin profile."""
    out, sid, csrf = await svc_login_step2(
        db,
        redis,
        body.pre_auth_token,
        body.code,
        _client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    response.set_cookie("aeino_adm", sid, **_admin_cookie_opts())
    response.set_cookie("aeino_adm_csrf", csrf, **_admin_csrf_cookie_opts())
    return out


@router.post("/login/totp-enroll/start", response_model=AdminTotpEnrollStartOut)
async def admin_login_totp_enroll_start(
    body: AdminLoginTotpEnrollStartIn,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
) -> AdminTotpEnrollStartOut:
    """First-login enrollment, step 1 — issue a fresh secret + QR for the
    pending pre-auth token. No session/CSRF: a brand-new admin cannot have
    one yet, since TOTP enrollment is mandatory before any session exists.
    """
    return await svc_login_totp_enroll_start(db, redis, body.pre_auth_token)


@router.post("/login/totp-enroll/finish", response_model=AdminLoginStep2Out)
async def admin_login_totp_enroll_finish(
    body: AdminLoginTotpEnrollFinishIn,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
) -> AdminLoginStep2Out:
    """First-login enrollment, step 2 — verify the first code and log in."""
    out, sid, csrf = await svc_login_totp_enroll_finish(
        db,
        redis,
        body.pre_auth_token,
        body.code,
        _client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    response.set_cookie("aeino_adm", sid, **_admin_cookie_opts())
    response.set_cookie("aeino_adm_csrf", csrf, **_admin_csrf_cookie_opts())
    return out


@router.post("/logout", response_model=MessageOkOut)
async def admin_logout(
    request: Request,
    response: Response,
    redis: Annotated[Redis, Depends(get_session_redis)],
    aeino_adm: str | None = Cookie(default=None),
) -> MessageOkOut:
    if aeino_adm:
        session = await get_admin_session(redis, aeino_adm)
        if session:
            try:
                from operations.admin.audit.writer import write_login_event

                await write_login_event(
                    user_id=int(str(session["user_id"])),
                    event_type="admin.logout",
                    success=True,
                    ip=client_ip(request),
                    user_agent=request.headers.get("user-agent"),
                )
            except Exception as err:
                logger.warning("login_event_write_failed event=admin.logout: %s", err)
        await delete_admin_session(redis, aeino_adm)
    response.delete_cookie("aeino_adm", path="/")
    response.delete_cookie("aeino_adm_csrf", path="/")
    return MessageOkOut()


@router.get("/me", response_model=AdminMeOut)
async def admin_me(
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminMeOut:
    """Return current admin's profile + resolved permission matrix."""
    from operations.admin.rbac.service import svc_resolve_user_permissions

    perms = await svc_resolve_user_permissions(db, int(str(admin["id"])))
    user = await _fetch_full_admin(db, int(str(admin["id"])))
    return AdminMeOut(
        id=int(str(admin["id"])),
        email=str(admin["email"]),
        full_name=admin["full_name"],
        role=str(admin["role"]),
        permissions=perms,
        is_super_admin=str(admin["role"]) == "super_admin",
        force_password_change=bool(user["force_password_change"]) if user else False,
    )


async def _fetch_full_admin(db: AsyncSession, user_id: int) -> dict[str, object] | None:
    from sqlalchemy import select

    from .models import AdminUser

    stmt = select(AdminUser.id, AdminUser.force_password_change).where(AdminUser.id == user_id)
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


@router.post(
    "/change-password", response_model=MessageOkOut, dependencies=[Depends(require_admin_csrf)]
)
async def admin_change_password(
    body: AdminChangePasswordIn,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> MessageOkOut:
    await svc_change_password(db, int(str(admin["id"])), body.current_password, body.new_password)
    return MessageOkOut()


@router.post(
    "/totp/enroll",
    response_model=AdminTotpEnrollStartOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def admin_totp_enroll(
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminTotpEnrollStartOut:
    """Generate a fresh TOTP secret + recovery codes for this admin."""
    return await svc_start_totp_enroll(db, int(str(admin["id"])))


@router.post(
    "/totp/confirm", response_model=MessageOkOut, dependencies=[Depends(require_admin_csrf)]
)
async def admin_totp_confirm(
    body: AdminTotpEnrollConfirmIn,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> MessageOkOut:
    """Verify the first code post-enrollment. (Side effect handled in service.)"""
    await svc_confirm_totp_enroll(db, int(str(admin["id"])), body.code)
    return MessageOkOut()


@router.post("/activate", response_model=UserIdOut)
async def admin_activate(
    body: AdminActivateIn,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> UserIdOut:
    """Consume an invitation token + set the initial password."""
    user_id = await svc_activate(db, body.token, body.new_password)
    return UserIdOut(user_id=user_id)
