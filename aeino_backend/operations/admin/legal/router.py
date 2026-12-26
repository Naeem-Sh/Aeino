"""Admin legal router — /api/admin/legal/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import get_admin_user, require_admin_permission

from .schema import JudicialReportOut
from .service import svc_get_judicial_report

router = APIRouter(
    prefix="/api/admin/legal",
    tags=["admin.legal"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("judicial_report", "can_view")),
    ],
)


@router.get("/judicial-report", response_model=JudicialReportOut)
async def get_judicial_report(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    user_id: Annotated[int | None, Query(gt=0)] = None,
    phone: Annotated[str | None, Query(min_length=10, max_length=20)] = None,
    ceremony_id: Annotated[int | None, Query(gt=0)] = None,
) -> JudicialReportOut:
    """Generate a comprehensive judicial report for a user or single ceremony."""
    return await svc_get_judicial_report(db, user_id=user_id, phone=phone, ceremony_id=ceremony_id)
