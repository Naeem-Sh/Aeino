"""System settings router — /api/admin/settings/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_super_admin,
)
from operations.admin.shared_schemas import MessageOkOut

from .schema import SettingOut, SettingUpdate
from .service import svc_list_settings, svc_update_setting

router = APIRouter(
    prefix="/api/admin/settings",
    tags=["admin.settings"],
    dependencies=[Depends(get_admin_user)],
)


@router.get("/list", response_model=list[SettingOut])
async def list_settings(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
) -> list[SettingOut]:
    # Open to every admin, but filtered: a non-super caller never receives a
    # super-admin-only row or a risk.* threshold (see svc_list_settings).
    rows = await svc_list_settings(db, is_super_admin=str(admin.get("role")) == "super_admin")
    return [SettingOut(**r) for r in rows]


@router.patch(
    "/update",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def update_setting(
    body: SettingUpdate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    key: Annotated[str, Query(...)] = "",
) -> MessageOkOut:
    await svc_update_setting(db, key, body.value)
    return MessageOkOut()
