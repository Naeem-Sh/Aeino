"""Business logic for the user profile module."""

import logging
import secrets
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.stepup import require_stepup_otp
from operations.auth.utils import age_in_years, is_valid_iranian_national_id
from redis_cache import get_cache_redis

from .crud import (
    crud_count_users_with_national_id,
    crud_get_profile,
    crud_set_identity_verified,
    crud_update_profile,
)
from .schema import (
    IdentityInquireIn,
    IdentityInquireOut,
    IdentityVerifyIn,
    IdentityVerifyOut,
    UserProfileOut,
    UserProfileUpdate,
)

logger = logging.getLogger(__name__)

# ─────────────── identity inquiry tunables ───────────────

_IDENTITY_OTP_TTL_SECONDS = 120
_IDENTITY_OTP_CODE_LEN = 6
_HOST_MIN_AGE_YEARS = 18


def _identity_otp_key(user_id: int) -> str:
    return f"identity_otp:{user_id}"


def _identity_payload_key(user_id: int) -> str:
    """The {national_id, birth_date} pair the user just submitted — stored
    alongside the OTP code so the verify call doesn't trust the client's echo.
    """
    return f"identity_otp_payload:{user_id}"


async def svc_get_profile(db: AsyncSession, user_id: int) -> UserProfileOut:
    row = await crud_get_profile(db, user_id)
    if row is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    return UserProfileOut(**row)


async def svc_update_profile(
    db: AsyncSession, user_id: int, body: UserProfileUpdate
) -> UserProfileOut:
    data = body.model_dump(exclude_unset=True)
    # Name-lock: once the host has registered a bank card, full_name is frozen
    # (keeps the name↔bank identity binding stable). Only block an actual change,
    # so updating other profile fields (iban / push token) still works. Enforced
    # here AND on PATCH /auth/me so a direct API call can't bypass either path.
    if "full_name" in data:
        current = await crud_get_profile(db, user_id)
        current_name = current["full_name"] if current else None
        if data["full_name"] != current_name:
            from operations.bank_card.crud import crud_user_card_count

            if await crud_user_card_count(db, user_id) > 0:
                raise app_error(403, ErrorCode.PROFILE_NAME_LOCKED)
    await crud_update_profile(db, user_id, data)
    return await svc_get_profile(db, user_id)


# ─────────────── identity verification (profile-driven, ADR pending) ───────────────


async def svc_identity_inquire(
    db: AsyncSession, user_id: int, body: IdentityInquireIn
) -> IdentityInquireOut:
    """Begin profile-driven host identity verification.

    Validates the national_id (checksum + uniqueness) and the birth_date
    (min-age gate), generates a 6-digit code, stores it in Redis with a
    120-second TTL keyed by user_id, AND returns it in the response.

    The returned code is MVP-only — when the real NIO/ثبت احوال adapter
    lands, the response loses ``simulated_code`` and the code is delivered
    via SMS instead. The flow shape (inquire → verify) stays identical so
    the frontend doesn't change.

    Gated by a fresh step-up OTP (``operations.auth.stepup``) — proves the
    current session holder still controls the phone before this sensitive
    action, independent of the simulated code below.
    """
    await require_stepup_otp(user_id)

    if not is_valid_iranian_national_id(body.national_id):
        raise app_error(400, ErrorCode.NATIONAL_ID_INVALID)

    if age_in_years(body.birth_date) < _HOST_MIN_AGE_YEARS:
        raise app_error(400, ErrorCode.HOST_AGE_TOO_LOW, min_age=_HOST_MIN_AGE_YEARS)

    duplicate_count = await crud_count_users_with_national_id(db, body.national_id, user_id)
    if duplicate_count > 0:
        raise app_error(400, ErrorCode.NATIONAL_ID_ALREADY_USED)

    code = "".join(secrets.choice("0123456789") for _ in range(_IDENTITY_OTP_CODE_LEN))
    redis = get_cache_redis()
    payload = f"{body.national_id}|{body.birth_date.isoformat()}"
    try:
        await redis.setex(_identity_otp_key(user_id), _IDENTITY_OTP_TTL_SECONDS, code)
        await redis.setex(_identity_payload_key(user_id), _IDENTITY_OTP_TTL_SECONDS, payload)
    except Exception as err:
        logger.exception("identity_otp redis write failed for user %s: %s", user_id, err)
        raise app_error(500, ErrorCode.INTERNAL) from err

    return IdentityInquireOut(simulated_code=code, ttl_seconds=_IDENTITY_OTP_TTL_SECONDS)


async def svc_identity_verify(
    db: AsyncSession, user_id: int, body: IdentityVerifyIn
) -> IdentityVerifyOut:
    """Complete profile-driven identity verification.

    Looks up the Redis-stored code + payload from the prior /inquire call.
    On match, persists national_id + birth_date + host_identity_verified_at
    on the User row.
    """
    redis = get_cache_redis()
    try:
        stored_code = await redis.get(_identity_otp_key(user_id))
        stored_payload = await redis.get(_identity_payload_key(user_id))
    except Exception as err:
        logger.exception("identity_otp redis read failed for user %s: %s", user_id, err)
        raise app_error(500, ErrorCode.INTERNAL) from err

    if not stored_code or not stored_payload:
        raise app_error(400, ErrorCode.OTP_EXPIRED)

    if not secrets.compare_digest(str(stored_code), body.code):
        raise app_error(400, ErrorCode.OTP_INVALID)

    national_id, birth_date_iso = str(stored_payload).split("|", 1)
    birth_date = datetime.fromisoformat(birth_date_iso).date()
    verified_at = datetime.now(UTC)

    await crud_set_identity_verified(
        db,
        user_id,
        national_id=national_id,
        birth_date=birth_date,
        verified_at=verified_at,
    )

    # Burn the OTP — single-use. Non-fatal on Redis hiccup (TTL reaps it).
    try:
        await redis.delete(_identity_otp_key(user_id), _identity_payload_key(user_id))
    except Exception as err:
        logger.debug("identity_otp redis delete failed for user %s: %s", user_id, err)

    return IdentityVerifyOut(host_identity_verified_at=verified_at)
