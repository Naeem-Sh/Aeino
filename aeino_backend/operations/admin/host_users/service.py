"""Service layer for admin host-user management."""

from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.models import User

from .crud import (
    crud_get_host_user_detail,
    crud_search_host_users,
    crud_suspend_user,
    crud_unsuspend_user,
)

if TYPE_CHECKING:
    from .schema import HostUserSuspendIn


async def svc_search_host_users(
    db: AsyncSession, q: str, page: int, page_size: int
) -> tuple[list[dict[str, Any]], int]:
    return await crud_search_host_users(db, q, page, page_size)


async def svc_get_host_user_detail(db: AsyncSession, user_id: int) -> dict[str, Any]:
    data = await crud_get_host_user_detail(db, user_id)
    if not data:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    return data


async def svc_suspend_user(db: AsyncSession, user_id: int, payload: "HostUserSuspendIn") -> None:
    row = (await db.execute(select(User.id, User.suspended_at).where(User.id == user_id))).first()
    if not row:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    if row.suspended_at is not None:
        raise app_error(409, ErrorCode.HOST_USER_ALREADY_SUSPENDED)
    await crud_suspend_user(db, user_id, payload.reason)


async def svc_unsuspend_user(db: AsyncSession, user_id: int) -> None:
    row = (await db.execute(select(User.id, User.suspended_at).where(User.id == user_id))).first()
    if not row:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    if row.suspended_at is None:
        raise app_error(409, ErrorCode.HOST_USER_NOT_SUSPENDED)
    await crud_unsuspend_user(db, user_id)
