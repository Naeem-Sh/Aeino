"""Business logic for the auth module."""

import logging
import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from security import hash_otp_code, verify_otp_code
from settings import settings

from .crud import (
    count_otp_requests_since,
    create_otp_request,
    create_user,
    get_active_otp,
    get_user_by_id,
    get_user_by_phone,
    increment_otp_attempts,
    link_orphan_gifts_to_user,
    mark_otp_used,
    update_user_full_name,
)
from .schema import MeOut, MobileVerifyOtpOut, RequestOtpOut, UpdateMeIn, VerifyOtpOut
from .session import create_mobile_token, create_session, delete_mobile_session
from .utils import mock_otp_code, normalize_phone, to_ascii_digits

logger = logging.getLogger(__name__)


def _login_otp_failure_recorder(
    known_user_id: int | None,
    ip: str,
    user_agent: str | None,
    *,
    channel: str | None = None,
) -> Callable[[str], Awaitable[None]]:
    """Build the ``on_fail`` hook the two login paths hand to ``_consume_otp``.

    A brand-new phone has no user row yet, and ``login_events.user_id`` is NOT
    NULL — so a failure on a first-ever login is deliberately not recorded. It
    has nobody to be attributed to.
    """

    async def _on_fail(reason: str) -> None:
        if known_user_id is None:
            return
        metadata: dict[str, object] = {"reason": reason}
        if channel:
            metadata["channel"] = channel
        await _record_login_event(
            known_user_id, "host.login_otp_fail", False, ip, user_agent, metadata
        )

    return _on_fail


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


async def request_otp(db: AsyncSession, redis: Redis, phone: str) -> RequestOtpOut:
    """Validate rate limit, generate OTP, store hash, dispatch SMS."""
    phone = normalize_phone(phone)

    # Before anything else, and before an SMS is paid for: a number an admin has
    # suspended never receives a code. Keyed on the number rather than on the
    # account so the block survives the account row being deleted.
    from operations.admin.identity_suspension.service import assert_phone_not_suspended

    await assert_phone_not_suspended(db, phone)

    now = datetime.now(tz=UTC)
    since = now - timedelta(
        hours=1
    )  # ok: 1 hour is the window encoded in the setting name otp_rate_limit_per_hour

    count = await count_otp_requests_since(db, phone, since)
    if count >= settings.otp_rate_limit_per_hour:
        raise app_error(429, ErrorCode.OTP_RATE_LIMITED)

    if settings.sms_provider == "mock":
        code = mock_otp_code(phone, settings.otp_length)
    else:
        code = "".join(secrets.choice("0123456789") for _ in range(settings.otp_length))
    code_hash = hash_otp_code(code, settings.otp_hmac_key)
    expires_at = now + timedelta(seconds=settings.otp_expiry_seconds)

    await create_otp_request(db, phone, code_hash, expires_at)

    # Import here to avoid circular dependency at module load time
    from operations.notification.client import NotificationClient

    try:
        await NotificationClient().send_otp(phone, code)
    except Exception as err:
        # SMS provider failure (gateway unreachable, mis-configured, …) must surface
        # as a structured 503 — not the raw RuntimeError that would otherwise hit
        # the fallback handler as a 500 INTERNAL_ERROR and leak no useful signal to
        # the client. The OTP row is intentionally NOT rolled back: it counts toward
        # the per-phone rate limit so provider downtime cannot become a free retry
        # loop for attackers spraying phone numbers.
        logger.error("OTP dispatch failed for %s: %s", phone, err)
        raise app_error(503, ErrorCode.NOTIFICATION_DISPATCH_FAILED) from err

    return RequestOtpOut(message="auth.otp.sent", expires_in=settings.otp_expiry_seconds)


async def _consume_otp(
    db: AsyncSession,
    phone: str,
    code: str,
    now: datetime,
    on_fail: Callable[[str], Awaitable[None]] | None = None,
) -> None:
    """Validate and burn the newest live OTP for ``phone``. Raises on any failure.

    The single implementation of the OTP gate, shared by the cookie login, the
    mobile-token login and the session-less phone proof below — the three used
    to carry byte-identical copies of it, and the attempt counter was broken in
    two of them for exactly as long as that lasted.

    ``on_fail`` receives the failure reason (``"OTP_EXPIRED"`` /
    ``"OTP_TOO_MANY_ATTEMPTS"`` / ``"OTP_INVALID"``) before the corresponding
    error is raised; the login paths use it to write a ``login_events`` row.
    Callers that are not a login pass ``None``.
    """
    code = to_ascii_digits(code)
    otp = await get_active_otp(db, phone, now)
    if otp is None:
        if on_fail:
            await on_fail("OTP_EXPIRED")
        raise app_error(400, ErrorCode.OTP_EXPIRED)

    if int(otp["attempts"]) >= settings.otp_max_attempts:
        if on_fail:
            await on_fail("OTP_TOO_MANY_ATTEMPTS")
        raise app_error(400, ErrorCode.OTP_TOO_MANY_ATTEMPTS)

    await increment_otp_attempts(db, int(otp["id"]))

    if not verify_otp_code(code, str(otp["code_hash"]), settings.otp_hmac_key):
        # Commit BEFORE raising. `get_db_session` rolls the session back on any
        # exception, so an uncommitted increment is discarded along with the
        # failure that produced it — which is what left `otp_max_attempts`
        # unreachable and the code brute-forceable for the whole two-minute TTL.
        # The counter has to survive the very request that failed.
        #
        # Safe to commit here: the only pending write in the session at this
        # point is the increment itself. Both login paths do their user-row and
        # session work strictly after this function returns.
        await db.commit()
        if on_fail:
            await on_fail("OTP_INVALID")
        raise app_error(400, ErrorCode.OTP_INVALID)

    await mark_otp_used(db, int(otp["id"]), now)


async def consume_phone_otp(db: AsyncSession, phone: str, code: str) -> str:
    """Prove control of a phone number and burn the code — **no session created**.

    ``verify_otp`` below answers "who is logging in"; this answers the narrower
    "is the person holding this form the owner of this number", which is what a
    guest-facing action needs when it must not also hand out a login. The first
    caller is the ceremony-report form, where a logged-out guest and a logged-in
    host go through the identical check.

    Returns the normalized phone. Raises the same OTP error codes as login, so
    one set of client-side messages covers both. No ``login_events`` row: this
    is not a login, and writing one would put phantom sign-ins in a user's
    security history.
    """
    phone = normalize_phone(phone)
    await _consume_otp(db, phone, code, datetime.now(tz=UTC))
    return phone


async def verify_otp(
    db: AsyncSession,
    redis: Redis,
    phone: str,
    code: str,
    ip: str = "0.0.0.0",
    user_agent: str | None = None,
) -> tuple[VerifyOtpOut, str, str]:
    """Verify OTP, create session, return (out, sid, csrf_secret)."""
    phone = normalize_phone(phone)
    now = datetime.now(tz=UTC)

    # Resolve user early so failure events can be attributed to a known user_id.
    # New phones (first-ever login) have no row yet — failures for those are not logged
    # because login_events.user_id is NOT NULL.
    existing_user = await get_user_by_phone(db, phone)
    known_user_id: int | None = int(existing_user["id"]) if existing_user else None

    await _consume_otp(
        db, phone, code, now, _login_otp_failure_recorder(known_user_id, ip, user_agent)
    )

    if existing_user is None:
        user_id = await create_user(db, phone)
        full_name = None
        await _link_orphan_gifts_on_signup(db, user_id=user_id, phone=phone)
    else:
        if existing_user["suspended_at"] is not None:
            await _record_login_event(
                int(existing_user["id"]),
                "host.login_verify_otp",
                False,
                ip,
                user_agent,
                {"reason": "ACCOUNT_SUSPENDED"},
            )
            raise app_error(403, ErrorCode.ACCOUNT_SUSPENDED)
        user_id = int(existing_user["id"])
        full_name = existing_user["full_name"]

    lifetime = settings.host_session_lifetime_days * 86400
    sid, csrf_secret = await create_session(redis, user_id, lifetime, phone=phone)
    await _record_login_event(user_id, "host.login_verify_otp", True, ip, user_agent)

    return VerifyOtpOut(full_name=full_name), sid, csrf_secret


async def update_me(db: AsyncSession, user_id: int, body: UpdateMeIn) -> MeOut:
    """Update the user's full_name and return the refreshed profile."""
    await update_user_full_name(db, user_id, body.full_name)
    return await get_me(db, user_id)


async def _link_orphan_gifts_on_signup(
    db: AsyncSession,
    *,
    user_id: int,
    phone: str,
) -> None:
    """Attach gifts paid earlier from the same phone to the freshly-created
    user row (ADR 0021 § P1, eager half).

    Idempotent: only rows with ``payer_user_id IS NULL`` are touched, so a
    re-run after a partial failure does not double-link. The current guest
    flow always sets ``payer_user_id`` at creation time, so this UPDATE is
    dormant in production today — it activates only when a future flow lets
    guests pay before binding to a user row.
    """
    linked_ids = await link_orphan_gifts_to_user(db, user_id=user_id, phone=phone)
    if not linked_ids:
        return
    try:
        from operations.admin.audit.writer import record_admin_action

        await record_admin_action(
            actor_user_id=user_id,
            actor_role="system.signup",
            action="user.gift_history_linked",
            resource_type="user",
            resource_id=user_id,
            metadata={"linked_gift_count": len(linked_ids)},
        )
    except Exception as err:  # pragma: no cover — audit must never block signup
        logger.warning("audit enqueue failed for gift_history_linked: %s", err)


async def mobile_verify_otp(
    db: AsyncSession,
    redis: Redis,
    phone: str,
    code: str,
    ip: str = "0.0.0.0",
    user_agent: str | None = None,
) -> MobileVerifyOtpOut:
    """Verify OTP and return a bearer token (no cookies set).

    Uses identical OTP validation as verify_otp; issues a mobile token instead
    of a Redis session + cookie pair.  The single-session invariant is enforced:
    any prior mobile token for this user is revoked atomically.
    """
    phone = normalize_phone(phone)
    now = datetime.now(tz=UTC)

    existing_user = await get_user_by_phone(db, phone)
    known_user_id: int | None = int(existing_user["id"]) if existing_user else None

    await _consume_otp(
        db,
        phone,
        code,
        now,
        _login_otp_failure_recorder(known_user_id, ip, user_agent, channel="mobile"),
    )

    if existing_user is None:
        user_id = await create_user(db, phone)
        full_name = None
        await _link_orphan_gifts_on_signup(db, user_id=user_id, phone=phone)
    else:
        if existing_user["suspended_at"] is not None:
            await _record_login_event(
                int(existing_user["id"]),
                "host.login_verify_otp",
                False,
                ip,
                user_agent,
                {"reason": "ACCOUNT_SUSPENDED", "channel": "mobile"},
            )
            raise app_error(403, ErrorCode.ACCOUNT_SUSPENDED)
        user_id = int(existing_user["id"])
        full_name = existing_user["full_name"]

    lifetime = settings.mobile_token_lifetime_days * 86400
    raw_token, _ = await create_mobile_token(redis, user_id, lifetime)
    await _record_login_event(
        user_id, "host.login_verify_otp", True, ip, user_agent, {"channel": "mobile"}
    )

    return MobileVerifyOtpOut(
        access_token=raw_token,
        token_type="bearer",  # noqa: S106
        expires_in=lifetime,
        full_name=full_name,
    )


async def mobile_logout_by_token(redis: Redis, raw_token: str, user_id: int) -> None:
    """Revoke a mobile bearer token."""
    await delete_mobile_session(redis, raw_token, user_id)


async def get_me(db: AsyncSession, user_id: int) -> MeOut:
    """Return the full user record for the /me endpoint."""
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    return MeOut(
        id=int(user["id"]),
        phone=str(user["phone"]),
        full_name=user["full_name"],
        kyc_status=str(user["kyc_status"]),
        host_identity_verified_at=user["host_identity_verified_at"],
    )
