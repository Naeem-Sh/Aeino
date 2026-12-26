"""FastAPI dependencies for authentication and CSRF validation."""

import hmac
from typing import Annotated

from fastapi import Cookie, Depends, Header
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from errors import ErrorCode, app_error
from redis_cache import get_session_redis

from .crud import get_user_by_id
from .schema import MeOut
from .session import get_mobile_session, get_session


def _bearer_token(authorization: str | None) -> str | None:
    """Extract raw token from 'Authorization: Bearer <token>', or None."""
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:].strip() or None
    return None


async def _resolve_user(db: AsyncSession, redis: Redis, user_id: int) -> MeOut:
    """Shared user-lookup + suspension-check used by both auth paths."""
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise app_error(401, ErrorCode.UNAUTHORIZED)
    if user["suspended_at"] is not None:
        raise app_error(403, ErrorCode.ACCOUNT_SUSPENDED)
    return MeOut(
        id=int(user["id"]),
        phone=str(user["phone"]),
        full_name=user["full_name"],
        kyc_status=str(user["kyc_status"]),
        host_identity_verified_at=user["host_identity_verified_at"],
    )


async def get_current_user(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    aeino_pub: str | None = Cookie(default=None),
    aeino_dash: str | None = Cookie(default=None),
) -> MeOut:
    """Resolve caller identity — supports both mobile bearer tokens and web cookies.

    Mobile path: Authorization: Bearer <raw_token> → mobile Redis token store.
    Web path   : aeino_pub / aeino_dash cookie    → standard Redis session.
    """
    raw_token = _bearer_token(authorization)
    if raw_token is not None:
        session = await get_mobile_session(redis, raw_token)
        if session is None:
            raise app_error(401, ErrorCode.SESSION_EXPIRED)
        return await _resolve_user(db, redis, int(str(session["user_id"])))

    sid = aeino_pub or aeino_dash
    if not sid:
        raise app_error(401, ErrorCode.UNAUTHORIZED)

    session = await get_session(redis, sid)
    if session is None:
        raise app_error(401, ErrorCode.SESSION_EXPIRED)

    return await _resolve_user(db, redis, int(str(session["user_id"])))


async def optional_current_user(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    aeino_pub: str | None = Cookie(default=None),
    aeino_dash: str | None = Cookie(default=None),
) -> MeOut | None:
    """Like get_current_user but returns None instead of raising 401.

    Supports both mobile bearer tokens and web session cookies.
    """
    raw_token = _bearer_token(authorization)
    if raw_token is not None:
        session = await get_mobile_session(redis, raw_token)
        if session is None:
            return None
        user_id = int(str(session["user_id"]))
        user = await get_user_by_id(db, user_id)
        if user is None or user["suspended_at"] is not None:
            return None
        return MeOut(
            id=int(user["id"]),
            phone=str(user["phone"]),
            full_name=user["full_name"],
            kyc_status=str(user["kyc_status"]),
            host_identity_verified_at=user["host_identity_verified_at"],
        )

    sid = aeino_pub or aeino_dash
    if not sid:
        return None
    session = await get_session(redis, sid)
    if session is None:
        return None
    user_id = int(str(session["user_id"]))
    user = await get_user_by_id(db, user_id)
    if user is None or user["suspended_at"] is not None:
        return None
    return MeOut(
        id=int(user["id"]),
        phone=str(user["phone"]),
        full_name=user["full_name"],
        kyc_status=str(user["kyc_status"]),
        host_identity_verified_at=user["host_identity_verified_at"],
    )


async def require_csrf(
    redis: Annotated[Redis, Depends(get_session_redis)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
    aeino_pub: str | None = Cookie(default=None),
    aeino_dash: str | None = Cookie(default=None),
) -> None:
    """Validate CSRF for web clients; skip for mobile bearer token clients.

    Bearer token requests are CSRF-immune: the browser SOP prevents a malicious
    page from setting Authorization headers cross-origin, so the double-submit
    cookie pattern is not needed and would only add friction for mobile clients.
    """
    if _bearer_token(authorization) is not None:
        return

    if not x_csrf_token:
        raise app_error(403, ErrorCode.CSRF_INVALID)

    sid = aeino_pub or aeino_dash
    if not sid:
        raise app_error(401, ErrorCode.UNAUTHORIZED)

    session = await get_session(redis, sid)
    if session is None:
        raise app_error(401, ErrorCode.SESSION_EXPIRED)

    stored = str(session.get("csrf_secret", ""))
    if not hmac.compare_digest(stored, x_csrf_token):
        raise app_error(403, ErrorCode.CSRF_INVALID)
