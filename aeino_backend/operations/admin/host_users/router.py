"""Admin host-user management router — /api/admin/host-users/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.audit.read_log import record_admin_read
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)
from operations.admin.shared_schemas import OkOut

from .schema import HostUserDetail, HostUserListItem, HostUserSearchOut, HostUserSuspendIn
from .service import (
    svc_get_host_user_detail,
    svc_search_host_users,
    svc_suspend_user,
    svc_unsuspend_user,
)

router = APIRouter(
    prefix="/api/admin/host-users",
    tags=["admin.host_users"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("host_user_mgmt", "can_view")),
    ],
)


@router.get("/search", response_model=HostUserSearchOut)
async def search_host_users(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    q: Annotated[str, Query()] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=100)] = 20,
) -> HostUserSearchOut:
    items_data, total = await svc_search_host_users(db, q, page, page_size)
    return HostUserSearchOut(
        items=[HostUserListItem(**item) for item in items_data],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/detail", response_model=HostUserDetail)
async def get_host_user_detail(
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query()],
) -> HostUserDetail:
    data = await svc_get_host_user_detail(db, id)
    await record_admin_read(
        request=request,
        admin=admin,
        action="admin.view.host_user_detail",
        resource_type="user",
        resource_id=id,
        metadata={
            "has_national_id": data.get("national_id") is not None,
            "has_iban": data.get("iban") is not None,
        },
    )
    return HostUserDetail(**data)


@router.post(
    "/suspend",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("host_user_mgmt", "can_edit")),
    ],
)
async def suspend_host_user(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query()],
    payload: HostUserSuspendIn,
) -> OkOut:
    await svc_suspend_user(db, id, payload)
    return OkOut()


@router.post(
    "/unsuspend",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("host_user_mgmt", "can_edit")),
    ],
)
async def unsuspend_host_user(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query()],
) -> OkOut:
    await svc_unsuspend_user(db, id)
    return OkOut()
