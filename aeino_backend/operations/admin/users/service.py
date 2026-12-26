"""Service layer for admin user management."""

import hashlib
import secrets
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.admin.auth.crud import insert_invitation
from settings import settings

from .crud import (
    crud_clear_password,
    crud_count_super_admins,
    crud_create_admin_shell,
    crud_email_exists,
    crud_get_admin_user,
    crud_list_admin_users,
    crud_replace_group_memberships,
    crud_reset_totp,
    crud_update_admin_user,
)
from .schema import AdminUserListOut

if TYPE_CHECKING:
    from .schema import AdminInviteIn, AdminUserUpdate


async def svc_list_admin_users(db: AsyncSession, page: int, page_size: int) -> AdminUserListOut:
    users, total = await crud_list_admin_users(db, page, page_size)
    from .schema import AdminUserOut

    return AdminUserListOut(
        items=[AdminUserOut(**u) for u in users],
        total=total,
        page=page,
        page_size=page_size,
    )


async def svc_get_admin_user(db: AsyncSession, user_id: int) -> dict[str, Any]:
    u = await crud_get_admin_user(db, user_id)
    if not u:
        raise app_error(404, ErrorCode.ADMIN_USER_NOT_FOUND)
    return u


def _gen_token() -> tuple[str, str]:
    """Return (plaintext_token, sha256_hash)."""
    plain = secrets.token_urlsafe(32)
    digest = hashlib.sha256(plain.encode("utf-8")).hexdigest()
    return plain, digest


def _activation_url(token: str) -> str:
    # st3: ignore — one-time activation token in email link; expiry + single-use mitigate leakage
    return f"{settings.admin_frontend_base_url.rstrip('/')}/activate?token={token}"


async def svc_invite_admin(
    db: AsyncSession,
    payload: "AdminInviteIn",
    invited_by: int,
) -> dict[str, Any]:
    if await crud_email_exists(db, payload.email):
        raise app_error(409, ErrorCode.ADMIN_EMAIL_TAKEN)

    user_id = await crud_create_admin_shell(
        db,
        email=str(payload.email),
        full_name=payload.full_name,
        phone=payload.phone,
        role=payload.role,
    )
    if payload.group_ids:
        await crud_replace_group_memberships(db, user_id, payload.group_ids)

    plain, digest = _gen_token()
    await insert_invitation(db, user_id, digest, invited_by, expires_in_hours=48)
    return {
        "user_id": user_id,
        "invitation_token": plain,
        "activation_url": _activation_url(plain),
        "expires_in_hours": 48,
    }


async def svc_update_admin_user(
    db: AsyncSession,
    user_id: int,
    payload: "AdminUserUpdate",
    actor_id: int,
) -> None:
    existing = await crud_get_admin_user(db, user_id)
    if not existing:
        raise app_error(404, ErrorCode.ADMIN_USER_NOT_FOUND)

    # Never let an admin disable themselves. (Demote-to-host no longer exists —
    # staff live in their own table now, ADR 0039.)
    if user_id == actor_id and payload.is_active is False:
        raise app_error(400, ErrorCode.ADMIN_CANT_REMOVE_SELF)

    # Protect the last super_admin
    if existing["role"] == "super_admin" and payload.role and payload.role != "super_admin":
        if (await crud_count_super_admins(db)) <= 1:
            raise app_error(400, ErrorCode.ADMIN_CANT_REMOVE_LAST_SUPER)
    if existing["role"] == "super_admin" and payload.is_active is False:
        if (await crud_count_super_admins(db)) <= 1:
            raise app_error(400, ErrorCode.ADMIN_CANT_REMOVE_LAST_SUPER)

    values: dict[str, Any] = {}
    for k in ("full_name", "role", "is_active", "suspended_reason"):
        v = getattr(payload, k)
        if v is not None:
            values[k] = v

    if values:
        await crud_update_admin_user(db, user_id, values)

    if payload.group_ids is not None:
        await crud_replace_group_memberships(db, user_id, payload.group_ids)


async def svc_reset_totp(db: AsyncSession, user_id: int) -> None:
    ok = await crud_reset_totp(db, user_id)
    if not ok:
        raise app_error(404, ErrorCode.ADMIN_USER_NOT_FOUND)


async def svc_reset_password(db: AsyncSession, user_id: int, invited_by: int) -> dict[str, Any]:
    """Clear password + create a fresh invitation token. Returns the URL."""
    ok = await crud_clear_password(db, user_id)
    if not ok:
        raise app_error(404, ErrorCode.ADMIN_USER_NOT_FOUND)
    plain, digest = _gen_token()
    await insert_invitation(db, user_id, digest, invited_by, expires_in_hours=24)
    return {
        "user_id": user_id,
        "invitation_token": plain,
        "activation_url": _activation_url(plain),
    }
