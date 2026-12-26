"""Step-up OTP — a short-lived, explicit re-authentication gate for sensitive
profile actions (civil-registry identity verification, bank card registration).

Distinct from the login OTP (``request_otp``/``verify_otp`` in ``service.py``):
the login OTP proves phone ownership once, at session creation. Step-up OTP
proves the CURRENT holder of an already-authenticated session still controls
the phone, immediately before a sensitive write — closing the gap where a
hijacked or idle session could silently register a bank card or civil-registry
identity with no fresh signal from the user's phone.

Enforcement is server-side and single-use: ``require_stepup_otp`` deletes the
verified flag on read, so each sensitive action needs its own fresh step-up
OTP even if two gated actions happen back-to-back.
"""

import logging
import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from redis_cache import get_cache_redis
from security import hash_otp_code, verify_otp_code
from settings import settings

from .schema import MeOut, StepUpOtpRequestOut, StepUpOtpVerifyOut
from .utils import mock_otp_code, to_ascii_digits

logger = logging.getLogger(__name__)

_STEPUP_OTP_TTL_SETTING_KEY = "stepup.otp_ttl_seconds"
_STEPUP_OTP_TTL_DEFAULT_SECONDS = 300
_STEPUP_RATE_WINDOW_SECONDS = 3600


def _stepup_code_key(user_id: int) -> str:
    return f"stepup_otp:{user_id}"


def _stepup_attempts_key(user_id: int) -> str:
    return f"stepup_otp_attempts:{user_id}"


def _stepup_verified_key(user_id: int) -> str:
    return f"stepup_otp_verified:{user_id}"


def _stepup_rate_key(user_id: int) -> str:
    return f"stepup_otp_rate:{user_id}"


async def _stepup_ttl_seconds(db: AsyncSession) -> int:
    """Tier-1 configurable TTL — falls back to the hardcoded default on any
    read failure (missing row, DB hiccup) so step-up never hard-fails because
    of a config lookup.
    """
    from operations.admin.system_setting.crud import crud_get_setting

    try:
        row = await crud_get_setting(db, _STEPUP_OTP_TTL_SETTING_KEY)
    except Exception as err:
        logger.debug("stepup_otp_ttl setting read failed, using default: %s", err)
        return _STEPUP_OTP_TTL_DEFAULT_SECONDS
    if row is None:
        return _STEPUP_OTP_TTL_DEFAULT_SECONDS
    val = row["value"]
    try:
        return int(val) if isinstance(val, int) else int(str(val))
    except (TypeError, ValueError):
        return _STEPUP_OTP_TTL_DEFAULT_SECONDS


async def svc_stepup_request(db: AsyncSession, current_user: MeOut) -> StepUpOtpRequestOut:
    """Generate a step-up OTP, dispatch it via SMS, and rate-limit requests."""
    ttl = await _stepup_ttl_seconds(db)
    redis = get_cache_redis()

    rate_key = _stepup_rate_key(current_user.id)
    try:
        count = await redis.incr(rate_key)
        if count == 1:
            await redis.expire(rate_key, _STEPUP_RATE_WINDOW_SECONDS)
    except Exception as err:
        logger.exception("stepup_otp rate redis failed for user %s: %s", current_user.id, err)
        raise app_error(500, ErrorCode.INTERNAL) from err
    if count > settings.otp_rate_limit_per_hour:
        raise app_error(429, ErrorCode.OTP_RATE_LIMITED)

    if settings.sms_provider == "mock":
        code = mock_otp_code(current_user.phone, settings.otp_length)
    else:
        code = "".join(secrets.choice("0123456789") for _ in range(settings.otp_length))
    code_hash = hash_otp_code(code, settings.otp_hmac_key)

    try:
        await redis.setex(_stepup_code_key(current_user.id), ttl, code_hash)
        await redis.delete(_stepup_attempts_key(current_user.id))
    except Exception as err:
        logger.exception("stepup_otp redis write failed for user %s: %s", current_user.id, err)
        raise app_error(500, ErrorCode.INTERNAL) from err

    from operations.notification.client import NotificationClient

    try:
        await NotificationClient().send_otp(current_user.phone, code)
    except Exception as err:
        # OTP row already stored → counts toward the rate limit, same rationale
        # as the login OTP (see auth/service.py::request_otp): provider downtime
        # must not become a free retry loop.
        logger.error("stepup OTP dispatch failed for user %s: %s", current_user.id, err)
        raise app_error(503, ErrorCode.NOTIFICATION_DISPATCH_FAILED) from err

    return StepUpOtpRequestOut(expires_in=ttl)


async def svc_stepup_verify(db: AsyncSession, current_user: MeOut, code: str) -> StepUpOtpVerifyOut:
    """Verify the step-up OTP and set the single-use "verified" flag."""
    code = to_ascii_digits(code)
    redis = get_cache_redis()
    code_key = _stepup_code_key(current_user.id)
    attempts_key = _stepup_attempts_key(current_user.id)

    try:
        stored_hash = await redis.get(code_key)
        attempts_raw = await redis.get(attempts_key)
    except Exception as err:
        logger.exception("stepup_otp redis read failed for user %s: %s", current_user.id, err)
        raise app_error(500, ErrorCode.INTERNAL) from err

    if not stored_hash:
        raise app_error(400, ErrorCode.STEP_UP_OTP_EXPIRED)

    attempts = int(attempts_raw) if attempts_raw else 0
    if attempts >= settings.otp_max_attempts:
        try:
            await redis.delete(code_key, attempts_key)
        except Exception as err:
            logger.debug("stepup_otp cleanup failed for user %s: %s", current_user.id, err)
        raise app_error(400, ErrorCode.OTP_TOO_MANY_ATTEMPTS)

    if not verify_otp_code(code, str(stored_hash), settings.otp_hmac_key):
        try:
            code_ttl = await redis.ttl(code_key)
            await redis.incr(attempts_key)
            if code_ttl and code_ttl > 0:
                await redis.expire(attempts_key, code_ttl)
        except Exception as err:
            logger.debug(
                "stepup_otp attempt increment failed for user %s: %s", current_user.id, err
            )
        raise app_error(400, ErrorCode.STEP_UP_OTP_INVALID)

    ttl = await _stepup_ttl_seconds(db)
    try:
        await redis.delete(code_key, attempts_key)
        await redis.setex(_stepup_verified_key(current_user.id), ttl, "1")
    except Exception as err:
        logger.exception("stepup_otp verify-write failed for user %s: %s", current_user.id, err)
        raise app_error(500, ErrorCode.INTERNAL) from err

    return StepUpOtpVerifyOut(verified=True, expires_in=ttl)


async def require_stepup_otp(user_id: int) -> None:
    """Enforce + consume a verified step-up flag before a sensitive action.

    Single-use: the flag is deleted whether or not it was found, so each
    sensitive action (identity inquire, bank card add) needs its own fresh
    step-up OTP even when two gated actions happen back-to-back.
    """
    redis = get_cache_redis()
    key = _stepup_verified_key(user_id)
    try:
        deleted = await redis.delete(key)
    except Exception as err:
        logger.exception("stepup_otp consume failed for user %s: %s", user_id, err)
        raise app_error(500, ErrorCode.INTERNAL) from err
    if not deleted:
        raise app_error(403, ErrorCode.STEP_UP_OTP_REQUIRED)
