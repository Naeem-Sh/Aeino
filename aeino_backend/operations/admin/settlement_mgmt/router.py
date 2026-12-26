"""Admin settlement management router — /api/admin/settlement-mgmt/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.audit.writer import record_admin_action
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)
from operations.admin.shared_schemas import OkOut

from .schema import (
    MarkFailedIn,
    MarkPaidIn,
    SettlementAdminDetail,
    SettlementAdminListItem,
    SettlementAdminSearchOut,
)
from .service import (
    svc_get_settlement_detail,
    svc_list_settlements_admin,
    svc_manual_trigger_settlement,
    svc_mark_settlement_failed,
    svc_mark_settlement_paid,
)

router = APIRouter(
    prefix="/api/admin/settlement-mgmt",
    tags=["admin.settlement_mgmt"],
    dependencies=[Depends(get_admin_user)],
)


def _client_ip(request: Request) -> str:
    # Trusted-proxy-aware resolver (net_utils) — never the spoofable leftmost XFF.
    from net_utils import client_ip

    return client_ip(request)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@router.get(
    "/list",
    response_model=SettlementAdminSearchOut,
    dependencies=[Depends(require_admin_permission("settlement", "can_view"))],
)
async def list_settlements_admin(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    status: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=100)] = 20,
) -> SettlementAdminSearchOut:
    items_data, total = await svc_list_settlements_admin(db, status, page, page_size)
    return SettlementAdminSearchOut(
        items=[SettlementAdminListItem(**item) for item in items_data],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/detail",
    response_model=SettlementAdminDetail,
    dependencies=[Depends(require_admin_permission("settlement", "can_view"))],
)
async def get_settlement_detail(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> SettlementAdminDetail:
    data = await svc_get_settlement_detail(db, id)
    return SettlementAdminDetail(**data)


@router.post(
    "/trigger",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("settlement", "can_edit")),
    ],
)
async def trigger_settlement(
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> OkOut:
    await svc_manual_trigger_settlement(db, id)
    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.settlement.trigger_processing",
        resource_type="settlement",
        resource_id=id,
        request_method="POST",
        request_path="/api/admin/settlement-mgmt/trigger",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={"settlement_id": id},
    )
    return OkOut()


@router.post(
    "/mark-paid",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("settlement", "can_edit")),
    ],
)
async def mark_settlement_paid(
    payload: MarkPaidIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> OkOut:
    await svc_mark_settlement_paid(db, id, payload)
    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.settlement.mark_paid",
        resource_type="settlement",
        resource_id=id,
        request_method="POST",
        request_path="/api/admin/settlement-mgmt/mark-paid",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={"settlement_id": id, "admin_note": payload.note},
    )
    return OkOut()


@router.post(
    "/mark-failed",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("settlement", "can_edit")),
    ],
)
async def mark_settlement_failed(
    payload: MarkFailedIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> OkOut:
    await svc_mark_settlement_failed(db, id, payload)
    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.settlement.mark_failed",
        resource_type="settlement",
        resource_id=id,
        request_method="POST",
        request_path="/api/admin/settlement-mgmt/mark-failed",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={"settlement_id": id, "failure_reason": payload.reason},
    )
    return OkOut()
