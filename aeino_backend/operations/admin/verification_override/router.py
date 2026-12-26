"""Admin manual-override router — /api/admin/verifications/*.

Three placeholder verifications (ADR 0020) can be stamped by an admin with
the ``verification_override.can_edit`` permission flag when the host-toggle
path is wrong or the external partner is down:

* ``PUT /api/admin/verifications/ceremony_host_identity?id={ceremony_id}``
* ``PUT /api/admin/verifications/ceremony_death_inquiry?id={ceremony_id}``
* ``PUT /api/admin/verifications/bank_card_sheba_owner?id={bank_card_id}``

Every call records an explicit audit row via ``record_admin_action`` on top
of the per-request middleware row. The mandatory ``reason`` body field
ensures the audit trail captures *why* the override was applied.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.audit.read_log import record_admin_read
from operations.admin.audit.writer import record_admin_action
from operations.admin.auth.dependencies import (
    _client_ip,
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)
from operations.bank_card.schema import _mask_sheba
from security import decrypt_sheba

from .schema import (
    PendingBankCardItem,
    PendingBankCardListOut,
    UserBankCardItem,
    UserBankCardListOut,
    VerificationOverrideIn,
    VerificationOverrideOut,
)
from .service import (
    svc_admin_override_death_inquiry,
    svc_admin_override_host_identity,
    svc_admin_override_sheba_owner,
    svc_list_pending_bank_cards,
    svc_list_user_bank_cards,
)

router = APIRouter(
    prefix="/api/admin/verifications",
    tags=["admin.verifications"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_csrf),
        Depends(require_admin_permission("verification_override", "can_edit")),
    ],
)

# Read-only sub-router — no CSRF (GET endpoints), only view permission.
read_router = APIRouter(
    prefix="/api/admin/verifications",
    tags=["admin.verifications"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("verification_override", "can_view")),
    ],
)


@read_router.get("/pending_bank_cards", response_model=PendingBankCardListOut)
async def list_pending_bank_cards(
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> PendingBankCardListOut:
    rows = await svc_list_pending_bank_cards(db)
    items = [
        PendingBankCardItem(
            bank_card_id=int(r["id"]),
            user_id=int(r["user_id"]),
            host_full_name=r["full_name"],
            host_phone=str(r["phone"]),
            card_last_4=str(r["card_last_4"]),
            sheba_masked=_mask_sheba(decrypt_sheba(str(r["sheba_encrypted"]))),
            holder_name=str(r["holder_name"]),
            created_at=r["created_at"],
        )
        for r in rows
    ]
    await record_admin_read(
        request=request,
        admin=admin,
        action="admin.view.bank_cards_pending",
        resource_type="bank_card",
        resource_id=None,
        metadata={"count": len(items)},
    )
    return PendingBankCardListOut(items=items, total=len(items))


@read_router.get("/user_bank_cards", response_model=UserBankCardListOut)
async def list_user_bank_cards(
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    user_id: Annotated[int, Query(..., gt=0, description="host user id")] = 0,
) -> UserBankCardListOut:
    rows = await svc_list_user_bank_cards(db, user_id=user_id)
    items = [
        UserBankCardItem(
            bank_card_id=int(r["id"]),
            card_last_4=str(r["card_last_4"]),
            sheba_masked=_mask_sheba(decrypt_sheba(str(r["sheba_encrypted"]))),
            holder_name=str(r["holder_name"]),
            is_default=bool(r["is_default"]),
            verified_at=r["verified_at"],
            sheba_owner_verified_at=r["sheba_owner_verified_at"],
            created_at=r["created_at"],
        )
        for r in rows
    ]
    await record_admin_read(
        request=request,
        admin=admin,
        action="admin.view.bank_cards_user",
        resource_type="user",
        resource_id=user_id,
        metadata={"count": len(items)},
    )
    return UserBankCardListOut(user_id=user_id, items=items)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@router.put("/ceremony_host_identity", response_model=VerificationOverrideOut)
async def override_host_identity(
    body: VerificationOverrideIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(..., gt=0, description="ceremony_id")] = 0,
) -> VerificationOverrideOut:
    result = await svc_admin_override_host_identity(db, ceremony_id=id)

    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.override.host_identity_verified",
        resource_type="user",
        resource_id=int(result["target_id"]),
        request_method="PUT",
        request_path="/api/admin/verifications/ceremony_host_identity",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={
            "ceremony_id": id,
            "reason": body.reason[:500],
            "already_verified": bool(result["already_verified"]),
            "verified_at": result["verified_at"].isoformat(),
        },
    )
    return VerificationOverrideOut(**result)


@router.put("/ceremony_death_inquiry", response_model=VerificationOverrideOut)
async def override_death_inquiry(
    body: VerificationOverrideIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(..., gt=0, description="ceremony_id")] = 0,
) -> VerificationOverrideOut:
    result = await svc_admin_override_death_inquiry(db, ceremony_id=id)

    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.override.death_inquiry_verified",
        resource_type="ceremony",
        resource_id=int(result["target_id"]),
        request_method="PUT",
        request_path="/api/admin/verifications/ceremony_death_inquiry",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={
            "reason": body.reason[:500],
            "already_verified": bool(result["already_verified"]),
            "verified_at": result["verified_at"].isoformat(),
        },
    )
    return VerificationOverrideOut(**result)


@router.put("/bank_card_sheba_owner", response_model=VerificationOverrideOut)
async def override_sheba_owner(
    body: VerificationOverrideIn,
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(..., gt=0, description="bank_card_id")] = 0,
) -> VerificationOverrideOut:
    result = await svc_admin_override_sheba_owner(db, bank_card_id=id)

    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.override.sheba_owner_verified",
        resource_type="bank_card",
        resource_id=int(result["target_id"]),
        request_method="PUT",
        request_path="/api/admin/verifications/bank_card_sheba_owner",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={
            "owner_user_id": int(result.get("owner_user_id", 0)),
            "reason": body.reason[:500],
            "already_verified": bool(result["already_verified"]),
            "verified_at": result["verified_at"].isoformat(),
        },
    )
    return VerificationOverrideOut(
        target_type=result["target_type"],
        target_id=result["target_id"],
        verified_at=result["verified_at"],
        already_verified=result["already_verified"],
    )
