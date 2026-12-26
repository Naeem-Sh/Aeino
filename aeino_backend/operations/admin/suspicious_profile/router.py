"""Suspicious-profile admin endpoints — /api/admin/risk/*."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)
from operations.admin.shared_schemas import OkOut

from .schema import SuspiciousProfileItem, SuspiciousProfileListOut, SuspiciousProfileReviewIn
from .service import svc_list_suspicious_profiles, svc_review_suspicious_profile

router = APIRouter(
    prefix="/api/admin/risk",
    tags=["admin.risk"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("suspicious_profile", "can_view")),
    ],
)


@router.get("/suspicious-profiles", response_model=SuspiciousProfileListOut)
async def list_suspicious_profiles(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    status: Annotated[Literal["open", "dismissed", "confirmed"] | None, Query()] = None,
    only_suspended: Annotated[bool, Query()] = False,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=100)] = 20,
) -> SuspiciousProfileListOut:
    items, total, open_count = await svc_list_suspicious_profiles(
        db,
        status=status,
        only_suspended=only_suspended,
        q=q,
        page=page,
        page_size=page_size,
        is_super_admin=str(admin.get("role")) == "super_admin",
    )
    return SuspiciousProfileListOut(
        items=[SuspiciousProfileItem(**item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        open_count=open_count,
    )


@router.post(
    "/suspicious-profiles/review",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("suspicious_profile", "can_edit")),
    ],
)
async def review_suspicious_profile(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    payload: SuspiciousProfileReviewIn,
    id: Annotated[int, Query()],
) -> OkOut:
    await svc_review_suspicious_profile(
        db, flag_id=id, payload=payload, admin_user_id=int(str(admin["id"]))
    )
    return OkOut()
