"""Admin finance router — /api/admin/finance/*."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import get_admin_user, require_admin_permission

from .schema import (
    CeremonyRevenueOut,
    ReconciliationOut,
    RevenueBreakdownOut,
    RevenueSummaryOut,
)
from .service import (
    BREAKDOWN_KINDS,
    BREAKDOWN_SETUP_FEE,
    BreakdownKind,
    svc_get_ceremony_revenue,
    svc_get_reconciliation,
    svc_get_revenue_breakdown,
    svc_get_revenue_summary,
)

router = APIRouter(
    prefix="/api/admin/finance",
    tags=["admin.finance"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("finance_dashboard", "can_view")),
    ],
)


@router.get("/revenue-summary", response_model=RevenueSummaryOut)
async def get_revenue_summary(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
) -> RevenueSummaryOut:
    data = await svc_get_revenue_summary(db, from_date, to_date)
    return RevenueSummaryOut(**data)


@router.get("/revenue-breakdown", response_model=RevenueBreakdownOut)
async def get_revenue_breakdown(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
    kind: Annotated[BreakdownKind, Query()] = BREAKDOWN_SETUP_FEE,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> RevenueBreakdownOut:
    """The individual payments behind one revenue tile — which ceremony, when.

    Read-only, and gated by the same ``finance_dashboard:can_view`` the summary
    is: it exposes no figure the tile above it did not already total up.
    """
    # FastAPI already rejects anything outside the Literal; the membership check
    # is what keeps a *new* kind from silently falling through to a hard-coded
    # default the way an if/else pair used to.
    return await svc_get_revenue_breakdown(
        db,
        kind=kind if kind in BREAKDOWN_KINDS else BREAKDOWN_SETUP_FEE,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )


@router.get("/ceremony-revenue", response_model=CeremonyRevenueOut)
async def get_ceremony_revenue(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
    q: Annotated[str, Query(max_length=100)] = "",
) -> CeremonyRevenueOut:
    """Period revenue split by ceremony — which ceremonies earned the tiles.

    Read-only and gated by the same ``finance_dashboard:can_view`` as the
    summary: it re-cuts figures the tiles already total, and adds no field a
    viewer of this dashboard cannot already see.

    Unpaginated by design — the page filters, sorts and exports client-side, so
    a page at a time would export one page at a time. ``settings
    .admin_finance_ceremony_rows_max`` bounds it and the response flags
    ``truncated`` rather than silently cutting the tail.
    """
    return await svc_get_ceremony_revenue(db, from_date=from_date, to_date=to_date, q=q)


@router.get(
    "/reconcile",
    response_model=ReconciliationOut,
    dependencies=[Depends(require_admin_permission("finance_reconcile", "can_view"))],
)
async def get_reconciliation(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
) -> ReconciliationOut:
    return await svc_get_reconciliation(db, from_date, to_date)
