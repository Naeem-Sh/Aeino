"""Admin host-ceremonies router — /api/admin/host-ceremonies/*.

Reports and suspensions live here rather than under their own prefixes because
the operator reaches both from one place: a row in the ceremony table. The
report data model is in ``operations/ceremony_report`` and the suspension one in
``operations/admin/identity_suspension`` — this router is only their admin face.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)
from operations.admin.identity_suspension.schema import (
    CeremonySuspendIn,
    CeremonySuspensionStateOut,
    LiftSuspensionIn,
    SuspensionAppliedOut,
)
from operations.admin.identity_suspension.service import (
    svc_get_ceremony_suspension_state,
    svc_lift_suspension,
    svc_suspend_from_ceremony,
)
from operations.admin.shared_schemas import OkOut
from operations.ceremony_report.schema import (
    CeremonyReportListOut,
    OpenReportCountOut,
    ReviewReportIn,
)
from operations.ceremony_report.service import (
    svc_admin_list_reports,
    svc_admin_review_report,
    svc_count_open_reports,
)

from .schema import (
    AdminCeremonyDetail,
    AdminCeremonyListItem,
    AdminCeremonyListOut,
    CeremonyPreviewSample,
    CeremonyPreviewSampleListOut,
)
from .service import svc_get_ceremony_detail, svc_list_ceremonies, svc_list_preview_samples

router = APIRouter(
    prefix="/api/admin/host-ceremonies",
    tags=["admin.host_ceremonies"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("ceremony", "can_view")),
    ],
)


@router.get("/list", response_model=AdminCeremonyListOut)
async def list_ceremonies(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    q: Annotated[str, Query()] = "",
) -> AdminCeremonyListOut:
    items_data, total, open_report_count = await svc_list_ceremonies(db, q)
    return AdminCeremonyListOut(
        items=[AdminCeremonyListItem(**item) for item in items_data],
        total=total,
        open_report_count=open_report_count,
    )


@router.get("/preview-samples", response_model=CeremonyPreviewSampleListOut)
async def list_preview_samples(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> CeremonyPreviewSampleListOut:
    """Content Studio preview targets — real published ceremonies, newest first.

    The Studio frames the public site to edit its copy in place. The pages that
    take a ceremony code used to make the operator type one from memory; this
    hands them the codes that actually exist instead.
    """
    rows = await svc_list_preview_samples(db)
    return CeremonyPreviewSampleListOut(items=[CeremonyPreviewSample(**row) for row in rows])


@router.get("/detail", response_model=AdminCeremonyDetail)
async def get_ceremony_detail(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query()],
) -> AdminCeremonyDetail:
    data = await svc_get_ceremony_detail(db, id)
    return AdminCeremonyDetail(**data)


# ─── guest-filed reports ─────────────────────────────────────────────────────


@router.get("/reports", response_model=CeremonyReportListOut)
async def list_ceremony_reports(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    ceremony_id: Annotated[int | None, Query()] = None,
) -> CeremonyReportListOut:
    """Reports filed against one ceremony, or the whole queue when omitted."""
    return await svc_admin_list_reports(db, ceremony_id)


@router.get("/reports/open-count", response_model=OpenReportCountOut)
async def open_report_count(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> OpenReportCountOut:
    """Just the tally, for the sidebar alarm badge.

    Its own endpoint rather than a field on the list: the badge is polled on
    every admin screen, and paying for the full ceremony table each time to
    read one integer would be the wrong trade.
    """
    return OpenReportCountOut(open_count=await svc_count_open_reports(db))


@router.post(
    "/reports/review",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("ceremony", "can_edit")),
    ],
)
async def review_ceremony_report(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    payload: ReviewReportIn,
    id: Annotated[int, Query()],
) -> OkOut:
    await svc_admin_review_report(
        db, report_id=id, payload=payload, admin_user_id=int(str(admin["id"]))
    )
    return OkOut()


# ─── suspension ──────────────────────────────────────────────────────────────


@router.get("/suspension", response_model=CeremonySuspensionStateOut)
async def get_ceremony_suspension(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    ceremony_id: Annotated[int, Query()],
) -> CeremonySuspensionStateOut:
    """What is already blocked because of this ceremony, and its full history."""
    return await svc_get_ceremony_suspension_state(db, ceremony_id)


@router.post(
    "/suspend",
    response_model=SuspensionAppliedOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("ceremony", "can_edit")),
    ],
)
async def suspend_ceremony_identities(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    payload: CeremonySuspendIn,
    ceremony_id: Annotated[int, Query()],
) -> SuspensionAppliedOut:
    """Block the selected identifiers — host national id / principals' / phone."""
    return await svc_suspend_from_ceremony(
        db,
        ceremony_id=ceremony_id,
        payload=payload,
        admin_user_id=int(str(admin["id"])),
    )


@router.post(
    "/suspension/lift",
    response_model=OkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("ceremony", "can_edit")),
    ],
)
async def lift_ceremony_suspension(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    payload: LiftSuspensionIn,
    id: Annotated[int, Query()],
) -> OkOut:
    await svc_lift_suspension(
        db, suspension_id=id, payload=payload, admin_user_id=int(str(admin["id"]))
    )
    return OkOut()
