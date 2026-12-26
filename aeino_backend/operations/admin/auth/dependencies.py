"""FastAPI dependencies that validate an admin session.

These run AFTER the regular get_current_user for non-admin endpoints,
or stand alone for admin-only endpoints under /api/admin/*.

Stronger guarantees than host sessions:
  - IP binding (request IP must match session IP)
  - Different cookie name (aeino_adm vs aeino_dash / aeino_pub)
  - 8h non-rolling lifetime
"""

import hmac
import logging
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Cookie, Depends, Header, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from errors import ErrorCode, app_error
from net_utils import client_ip as _client_ip
from redis_cache import get_session_redis

from .crud import get_admin_by_id
from .session import get_admin_session

logger = logging.getLogger(__name__)


async def get_admin_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
    aeino_adm: str | None = Cookie(default=None),
) -> dict[str, object]:
    """Resolve the admin session cookie. Returns a dict (not Pydantic) so the audit
    middleware and downstream routers can read role/email without an extra query.
    """
    if not aeino_adm:
        raise app_error(401, ErrorCode.UNAUTHORIZED)

    session = await get_admin_session(redis, aeino_adm)
    if session is None:
        raise app_error(401, ErrorCode.SESSION_EXPIRED)

    # IP binding — silent revoke on mismatch
    if str(session.get("ip")) != _client_ip(request):
        try:
            from operations.admin.audit.writer import write_login_event

            await write_login_event(
                user_id=int(str(session["user_id"])),
                event_type="admin.ip_mismatch",
                success=False,
                ip=_client_ip(request),
                user_agent=request.headers.get("user-agent"),
                metadata={"expected_ip": str(session.get("ip"))},
            )
        except Exception as err:
            logger.warning("login_event_write_failed event=admin.ip_mismatch: %s", err)
        raise app_error(401, ErrorCode.ADMIN_IP_BINDING_MISMATCH)

    user_id = int(str(session["user_id"]))
    admin = await get_admin_by_id(db, user_id)
    if not admin or not admin["is_active"] or admin["suspended_at"] is not None:
        raise app_error(401, ErrorCode.ADMIN_LOCKED)

    return {
        "id": user_id,
        "email": admin["email"],
        "full_name": admin["full_name"],
        "role": admin["role"],
        "csrf_secret": session.get("csrf_secret"),
        "session_id": aeino_adm,
    }


async def require_admin_csrf(
    redis: Annotated[Redis, Depends(get_session_redis)],
    x_csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
    aeino_adm: str | None = Cookie(default=None),
) -> None:
    """Double-submit CSRF check for admin state-changing endpoints."""
    if not x_csrf_token or not aeino_adm:
        raise app_error(403, ErrorCode.CSRF_INVALID)
    session = await get_admin_session(redis, aeino_adm)
    if not session:
        raise app_error(401, ErrorCode.SESSION_EXPIRED)
    if not hmac.compare_digest(str(session.get("csrf_secret", "")), x_csrf_token):
        raise app_error(403, ErrorCode.CSRF_INVALID)


async def require_super_admin(
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
) -> dict[str, object]:
    if str(admin.get("role")) != "super_admin":
        raise app_error(403, ErrorCode.ACCESS_PERMISSION_DENIED)
    return admin


def require_admin_permission(entity_key: str, activity: str = "can_view") -> Callable[..., Any]:
    """Build a dependency that checks granular RBAC for an entity × activity pair.

    The actual check is performed against access_group_permission rows resolved
    via the user's access_group_member rows. super_admin always passes.
    """
    from operations.admin.rbac.service import svc_user_has_permission

    async def _check(
        admin: Annotated[dict[str, object], Depends(get_admin_user)],
        db: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> dict[str, object]:
        if str(admin.get("role")) == "super_admin":
            return admin
        allowed = await svc_user_has_permission(db, int(str(admin["id"])), entity_key, activity)
        if not allowed:
            raise app_error(403, ErrorCode.ACCESS_PERMISSION_DENIED)
        return admin

    return _check
