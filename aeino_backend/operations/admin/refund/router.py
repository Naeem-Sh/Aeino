"""Admin refund management router — /api/admin/refund/*."""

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
    RefundApproveIn,
    RefundInitiateIn,
    RefundListItem,
    RefundRejectIn,
    RefundRequestOut,
    RefundSearchOut,
)
from .service import (
    svc_approve_refund,
    svc_get_refund_detail,
    svc_initiate_refund,
    svc_list_refunds_admin,
    svc_reject_refund,
)

router = APIRouter(
    prefix="/api/admin/refund",
    tags=["admin.refund"],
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
    response_model=RefundSearchOut,
    dependencies=[Depends(require_admin_permission("refund", "can_view"))],
)
async def list_refunds(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    status: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=100)] = 20,
) -> RefundSearchOut:
    items_data, total = await svc_list_refunds_admin(db, status, page, page_size)
    return RefundSearchOut(
        items=[RefundListItem(**item) for item in items_data],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/detail",
    response_model=RefundRequestOut,
    dependencies=[Depends(require_admin_permission("refund", "can_view"))],
)
async def get_refund_detail(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> RefundRequestOut:
    data = await svc_get_refund_detail(db, id)
    return RefundRequestOut(**data)


@router.post(
    "/initiate",
    response_model=RefundRequestOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("refund", "can_create")),
    ],
)
async def initiate_refund(
    payload: RefundInitiateIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    gift_id: Annotated[int, Query(gt=0)],
) -> RefundRequestOut:
    admin_id = int(str(admin["id"]))
    result = await svc_initiate_refund(db, gift_id, payload, admin_id)
    await record_admin_action(
        actor_user_id=admin_id,
        actor_role=str(admin.get("role")),
        action="admin.refund.initiate",
        resource_type="gift",
        resource_id=gift_id,
        request_method="POST",
        request_path="/api/admin/refund/initiate",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={
            "refund_id": result["id"],
            "amount_snapshot": result["amount_snapshot"],
            "status": result["status"],
            "reason": payload.reason[:200],
        },
    )
    return RefundRequestOut(**result)


@router.post(
    "/approve",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("refund", "can_edit")),
    ],
)
async def approve_refund(
    payload: RefundApproveIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> OkOut:
    admin_id = int(str(admin["id"]))
    await svc_approve_refund(db, id, payload, admin_id)
    await record_admin_action(
        actor_user_id=admin_id,
        actor_role=str(admin.get("role")),
        action="admin.refund.approve",
        resource_type="refund_request",
        resource_id=id,
        request_method="POST",
        request_path="/api/admin/refund/approve",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={"refund_id": id, "admin_note": payload.note},
    )
    return OkOut()


@router.post(
    "/reject",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("refund", "can_edit")),
    ],
)
async def reject_refund(
    payload: RefundRejectIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> OkOut:
    admin_id = int(str(admin["id"]))
    await svc_reject_refund(db, id, payload, admin_id)
    await record_admin_action(
        actor_user_id=admin_id,
        actor_role=str(admin.get("role")),
        action="admin.refund.reject",
        resource_type="refund_request",
        resource_id=id,
        request_method="POST",
        request_path="/api/admin/refund/reject",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={"refund_id": id, "note": payload.note[:200]},
    )
    return OkOut()
