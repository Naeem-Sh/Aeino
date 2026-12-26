"""Admin user management router — /api/admin/users/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
    require_super_admin,
)
from operations.admin.shared_schemas import MessageOkOut

from .schema import (
    AdminInviteIn,
    AdminInviteOut,
    AdminResetPasswordOut,
    AdminResetTotpOut,
    AdminUserListOut,
    AdminUserOut,
    AdminUserUpdate,
)
from .service import (
    svc_get_admin_user,
    svc_invite_admin,
    svc_list_admin_users,
    svc_reset_password,
    svc_reset_totp,
    svc_update_admin_user,
)

router = APIRouter(
    prefix="/api/admin/users",
    tags=["admin.users"],
    dependencies=[Depends(get_admin_user)],
)


@router.get(
    "/list",
    response_model=AdminUserListOut,
    dependencies=[Depends(require_admin_permission("admin_user"))],
)
async def list_admin_users(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> AdminUserListOut:
    return await svc_list_admin_users(db, page, page_size)


@router.get(
    "/detail",
    response_model=AdminUserOut,
    dependencies=[Depends(require_admin_permission("admin_user"))],
)
async def get_admin_user_detail(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> AdminUserOut:
    u = await svc_get_admin_user(db, id)
    return AdminUserOut(**u)


@router.post(
    "/invite",
    response_model=AdminInviteOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def invite_admin(
    body: AdminInviteIn,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminInviteOut:
    out = await svc_invite_admin(db, body, int(str(admin["id"])))
    return AdminInviteOut(**out)


@router.patch(
    "/update",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def update_admin_user(
    body: AdminUserUpdate,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_update_admin_user(db, id, body, int(str(admin["id"])))
    return MessageOkOut()


@router.post(
    "/reset-totp",
    response_model=AdminResetTotpOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def reset_totp(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> AdminResetTotpOut:
    await svc_reset_totp(db, id)
    return AdminResetTotpOut(user_id=id, requires_re_enroll=True)


@router.post(
    "/reset-password",
    response_model=AdminResetPasswordOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def reset_password(
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> AdminResetPasswordOut:
    out = await svc_reset_password(db, id, int(str(admin["id"])))
    return AdminResetPasswordOut(**out)
