"""IP blocklist admin endpoints — /api/admin/security/..."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_super_admin,
)
from shared_schemas import StatusResponse

from .schema import IpBlocklistIn, IpBlocklistListOut, IpBlocklistOut
from .service import svc_block_ip, svc_list_blocked_ips, svc_unblock_ip

router = APIRouter(
    prefix="/api/admin/security",
    tags=["admin.security"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_super_admin),
    ],
)


@router.get("/blocked-ips", response_model=IpBlocklistListOut)
async def list_blocked_ips(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    db: AsyncSession = Depends(get_db_session),
) -> IpBlocklistListOut:
    return await svc_list_blocked_ips(db, page, page_size)


@router.post(
    "/block-ip",
    response_model=IpBlocklistOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def block_ip(
    payload: IpBlocklistIn,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: AsyncSession = Depends(get_db_session),
) -> IpBlocklistOut:
    return await svc_block_ip(
        db, payload.ip, payload.reason, int(str(admin["id"])), payload.expires_at
    )


@router.delete(
    "/block-ip",
    response_model=StatusResponse,
    dependencies=[Depends(require_admin_csrf)],
)
async def unblock_ip(
    ip: Annotated[str, Query(min_length=7, max_length=45)],
    db: AsyncSession = Depends(get_db_session),
) -> StatusResponse:
    await svc_unblock_ip(db, ip)
    return StatusResponse()
