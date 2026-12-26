"""Admin auth business logic."""

import hashlib
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from security import (
    decrypt_totp_secret,
    encrypt_totp_secret,
    generate_recovery_codes,
    generate_totp_secret,
    hash_password,
    totp_provisioning_uri,
    verify_password,
    verify_totp,
)

from .crud import (
    consume_invitation,
    enable_totp,
    get_admin_by_email,
    get_admin_by_id,
    increment_failed_login,
    increment_totp_failure,
    reset_failed_login,
    reset_totp_failure,
    set_new_password,
    set_totp_secret,
)
from .session import (
    create_admin_session,
    create_preauth,
    delete_preauth,
    peek_preauth,
)

if TYPE_CHECKING:
    from .schema import AdminLoginStep1Out, AdminLoginStep2Out, AdminTotpEnrollStartOut

import logging

logger = logging.getLogger(__name__)

_ADMIN_ROLES = ("admin", "super_admin", "support")
_LOGIN_LOCK_THRESHOLD = 5


async def _record_login_event(
    user_id: int,
    event_type: str,
    success: bool,
    ip: str,
    user_agent: str | None,
    metadata: dict[str, object] | None = None,
) -> None:
    """Write a login event without letting audit failure block the auth flow."""
    try:
        from operations.admin.audit.writer import write_login_event

        await write_login_event(user_id, event_type, success, ip, user_agent, metadata)
    except Exception as err:
        logger.warning("login_event_write_failed event=%s user_id=%s: %s", event_type, user_id, err)


async def svc_login_step1(
    db: AsyncSession,
    redis: Redis,
    email: str,
    password: str,
    ip: str = "0.0.0.0",
    user_agent: str | None = None,
) -> "AdminLoginStep1Out":
    """Verify email + password. Return pre-auth token if credentials are valid."""
    from .schema import AdminLoginStep1Out

    admin = await get_admin_by_email(db, email)
    # Use timing-uniform path even when the user does not exist
    if admin is None or admin["password_hash"] is None:
        # Run a dummy verify to keep timing similar
        verify_password(password, "$argon2id$v=19$m=65536,t=3,p=4$Yo+ZsGZxQfM+pkmJgEjK/A$invalid")
        raise app_error(401, ErrorCode.ADMIN_INVALID_CREDENTIALS)

    admin_id = int(admin["id"])  # type: ignore[call-overload]

    if not admin["is_active"] or admin["suspended_at"] is not None:
        await _record_login_event(
            admin_id,
            "admin.login_password_fail",
            False,
            ip,
            user_agent,
            {"reason": "ADMIN_LOCKED"},
        )
        raise app_error(403, ErrorCode.ADMIN_LOCKED)

    if admin["role"] not in _ADMIN_ROLES:
        await _record_login_event(
            admin_id,
            "admin.login_password_fail",
            False,
            ip,
            user_agent,
            {"reason": "ACCESS_PERMISSION_DENIED"},
        )
        raise app_error(403, ErrorCode.ACCESS_PERMISSION_DENIED)

    if admin["admin_login_locked_until"] is not None:
        if admin["admin_login_locked_until"] > datetime.now(UTC):  # type: ignore[operator]
            await _record_login_event(
                admin_id,
                "admin.login_password_fail",
                False,
                ip,
                user_agent,
                {"reason": "rate_limited"},
            )
            raise app_error(429, ErrorCode.ADMIN_LOCKED)

    if not verify_password(password, str(admin["password_hash"])):
        await increment_failed_login(db, admin_id, _LOGIN_LOCK_THRESHOLD)
        await _record_login_event(
            admin_id,
            "admin.login_password_fail",
            False,
            ip,
            user_agent,
        )
        raise app_error(401, ErrorCode.ADMIN_INVALID_CREDENTIALS)

    # Credentials OK — issue pre-auth token (TOTP step pending)
    needs_enroll = admin["totp_secret_encrypted"] is None or admin["totp_enabled_at"] is None
    stage = "totp_enroll" if needs_enroll else "totp"
    token = await create_preauth(redis, admin_id, stage=stage)
    await _record_login_event(admin_id, "admin.login_password_ok", True, ip, user_agent)

    return AdminLoginStep1Out(
        status="totp_enroll_required" if needs_enroll else "totp_required",
        pre_auth_token=token,
        requires_password_change=bool(admin["force_password_change"]),
        requires_totp_enroll=needs_enroll,
    )


async def svc_login_step2(
    db: AsyncSession,
    redis: Redis,
    pre_auth_token: str,
    code: str,
    ip: str,
    user_agent: str | None = None,
) -> tuple["AdminLoginStep2Out", str, str]:
    """Consume pre-auth token + verify TOTP → issue full admin session."""
    from .schema import AdminLoginStep2Out

    # Peek (don't consume) so a wrong code doesn't burn the token — the admin can
    # retry within the 5-minute window instead of restarting from the password.
    # The token is deleted only after the code verifies.
    preauth = await peek_preauth(redis, pre_auth_token)
    if not preauth:
        raise app_error(401, ErrorCode.ADMIN_TOTP_REQUIRED)

    if preauth.get("stage") != "totp":
        raise app_error(409, ErrorCode.ADMIN_FORCE_TOTP_ENROLL)

    user_id = int(preauth["user_id"])
    admin = await get_admin_by_id(db, user_id)
    if not admin:
        raise app_error(401, ErrorCode.ADMIN_INVALID_CREDENTIALS)

    if admin["totp_locked_until"] is not None:
        if admin["totp_locked_until"] > datetime.now(UTC):  # type: ignore[operator]
            raise app_error(429, ErrorCode.ADMIN_LOCKED)

    if not admin["totp_secret_encrypted"]:
        raise app_error(409, ErrorCode.ADMIN_FORCE_TOTP_ENROLL)

    secret = decrypt_totp_secret(str(admin["totp_secret_encrypted"]))
    if not verify_totp(secret, code):
        await increment_totp_failure(db, user_id)
        await _record_login_event(user_id, "admin.login_totp_fail", False, ip, user_agent)
        raise app_error(401, ErrorCode.ADMIN_TOTP_INVALID)

    # Code verified — now invalidate the pre-auth token (single-use on success).
    await delete_preauth(redis, pre_auth_token)
    await reset_totp_failure(db, user_id)
    await reset_failed_login(db, user_id, ip)

    sid, csrf = await create_admin_session(
        redis, user_id, str(admin["role"]), ip, email=str(admin["email"])
    )
    await _record_login_event(user_id, "admin.login_totp_ok", True, ip, user_agent)

    return (
        AdminLoginStep2Out(
            id=user_id,
            email=str(admin["email"]),
            full_name=admin["full_name"],
            role=str(admin["role"]),
        ),
        sid,
        csrf,
    )


async def svc_change_password(
    db: AsyncSession,
    user_id: int,
    current_password: str,
    new_password: str,
) -> None:
    admin = await get_admin_by_email_or_id(db, user_id)
    if not admin or not admin["password_hash"]:
        raise app_error(404, ErrorCode.ADMIN_USER_NOT_FOUND)

    if not verify_password(current_password, str(admin["password_hash"])):
        raise app_error(401, ErrorCode.ADMIN_INVALID_CREDENTIALS)

    _validate_password_strength(new_password)
    await set_new_password(db, user_id, hash_password(new_password))


async def get_admin_by_email_or_id(db: AsyncSession, user_id: int) -> dict[str, object] | None:
    """Helper used by change-password — needs password_hash that get_admin_by_id omits."""
    from sqlalchemy import select

    from .models import AdminUser

    stmt = select(AdminUser.id, AdminUser.email, AdminUser.password_hash).where(
        AdminUser.id == user_id
    )
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def svc_start_totp_enroll(
    db: AsyncSession,
    user_id: int,
) -> "AdminTotpEnrollStartOut":
    """Generate TOTP secret + recovery codes. Caller must call confirm to enable."""
    from .schema import AdminTotpEnrollStartOut

    admin = await get_admin_by_id(db, user_id)
    if not admin:
        raise app_error(404, ErrorCode.ADMIN_USER_NOT_FOUND)

    secret = generate_totp_secret()
    codes = generate_recovery_codes(8)
    encrypted = encrypt_totp_secret(secret)
    # Recovery codes stored as a JSON list of plain strings (small, fine for fallback)
    codes_blob = json.dumps(codes)

    # Persist the encrypted secret AND the codes immediately so the user can verify
    # against the same secret returned to them
    await set_totp_secret(db, user_id, encrypted, codes_blob)

    uri = totp_provisioning_uri(secret, account_name=str(admin["email"]) or f"admin-{user_id}")
    return AdminTotpEnrollStartOut(
        secret=secret,
        provisioning_uri=uri,
        recovery_codes=codes,
    )


async def svc_confirm_totp_enroll(
    db: AsyncSession,
    user_id: int,
    code: str,
) -> None:
    """Verify the first TOTP code → mark enrollment complete."""
    admin = await get_admin_by_id(db, user_id)
    if not admin or not admin["totp_secret_encrypted"]:
        raise app_error(409, ErrorCode.ADMIN_FORCE_TOTP_ENROLL)

    secret = decrypt_totp_secret(str(admin["totp_secret_encrypted"]))
    if not verify_totp(secret, code):
        raise app_error(401, ErrorCode.ADMIN_TOTP_INVALID)
    await enable_totp(db, user_id)


async def _resolve_enroll_preauth(redis: Redis, pre_auth_token: str) -> int:
    """Every admin account is created without TOTP (§ no-OTP-skip policy) and
    must enroll on first login. Login step 1 issues a `totp_enroll` pre-auth
    token for that case — this resolves it to a user id, or raises the same
    'contact admin' fallback error a genuinely broken/expired token should
    surface (e.g. the 5-minute pre-auth window ran out mid-enrollment).
    """
    preauth = await peek_preauth(redis, pre_auth_token)
    if not preauth or preauth.get("stage") != "totp_enroll":
        raise app_error(409, ErrorCode.ADMIN_FORCE_TOTP_ENROLL)
    return int(preauth["user_id"])


async def svc_login_totp_enroll_start(
    db: AsyncSession,
    redis: Redis,
    pre_auth_token: str,
) -> "AdminTotpEnrollStartOut":
    """First-login self-enrollment — start step. Scoped to the login pre-auth
    token so a brand-new admin can set up TOTP without already having a full
    session (which they cannot have: TOTP is mandatory to obtain one).
    """
    user_id = await _resolve_enroll_preauth(redis, pre_auth_token)
    return await svc_start_totp_enroll(db, user_id)


async def svc_login_totp_enroll_finish(
    db: AsyncSession,
    redis: Redis,
    pre_auth_token: str,
    code: str,
    ip: str,
    user_agent: str | None = None,
) -> tuple["AdminLoginStep2Out", str, str]:
    """First-login self-enrollment — confirm step. Verifies the first code and,
    on success, logs the admin in immediately (same as the normal TOTP step).
    """
    from .schema import AdminLoginStep2Out

    user_id = await _resolve_enroll_preauth(redis, pre_auth_token)
    admin = await get_admin_by_id(db, user_id)
    if not admin:
        raise app_error(401, ErrorCode.ADMIN_INVALID_CREDENTIALS)

    if admin["totp_locked_until"] is not None:
        if admin["totp_locked_until"] > datetime.now(UTC):  # type: ignore[operator]
            raise app_error(429, ErrorCode.ADMIN_LOCKED)

    try:
        await svc_confirm_totp_enroll(db, user_id, code)
    except Exception:
        await increment_totp_failure(db, user_id)
        await _record_login_event(user_id, "admin.login_totp_enroll_fail", False, ip, user_agent)
        raise

    await delete_preauth(redis, pre_auth_token)
    await reset_totp_failure(db, user_id)
    await reset_failed_login(db, user_id, ip)

    sid, csrf = await create_admin_session(
        redis, user_id, str(admin["role"]), ip, email=str(admin["email"])
    )
    await _record_login_event(user_id, "admin.login_totp_enroll_ok", True, ip, user_agent)

    return (
        AdminLoginStep2Out(
            id=user_id,
            email=str(admin["email"]),
            full_name=admin["full_name"],
            role=str(admin["role"]),
        ),
        sid,
        csrf,
    )


async def svc_activate(
    db: AsyncSession,
    token: str,
    new_password: str,
) -> int:
    """Consume an invitation token, set password, return user_id."""
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    inv = await consume_invitation(db, token_hash)
    if not inv:
        raise app_error(404, ErrorCode.ADMIN_USER_NOT_FOUND)

    _validate_password_strength(new_password)
    await set_new_password(db, int(inv["user_id"]), hash_password(new_password))  # type: ignore[call-overload]
    return int(inv["user_id"])  # type: ignore[call-overload, no-any-return]


def _validate_password_strength(password: str) -> None:
    if len(password) < 10:
        raise app_error(400, ErrorCode.VALIDATION, reason="password.too_short")
    classes = sum(
        [
            any(c.isupper() for c in password),
            any(c.islower() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        raise app_error(400, ErrorCode.VALIDATION, reason="password.weak")
