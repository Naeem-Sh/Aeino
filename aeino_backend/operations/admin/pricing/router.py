"""Admin pricing router — /api/admin/pricing/*.

Auth model:
  - router-level: admin session + super_admin, on every route. The read is not
    "same as the Settings panel": these keys are withheld from
    /api/admin/settings/list, and the rule carries the refund four-eyes
    threshold, which a refund operator could use to keep every refund just
    under it. Gated at the router so a route added later cannot miss it.
  - update: + CSRF — it changes what every guest is charged
  - preview: CSRF-exempt read-only POST (computes, writes nothing)
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_super_admin,
)

from .schema import PricingOut, PricingPreviewIn, PricingPreviewOut, PricingUpdate
from .service import svc_get_pricing, svc_preview_pricing, svc_update_pricing

router = APIRouter(
    prefix="/api/admin/pricing",
    tags=["admin.pricing"],
    dependencies=[Depends(get_admin_user), Depends(require_super_admin)],
)


@router.get("", response_model=PricingOut)
async def get_pricing(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> PricingOut:
    return await svc_get_pricing(db)


@router.put(
    "",
    response_model=PricingOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def update_pricing(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    payload: PricingUpdate,
    admin: Annotated[dict[str, object], Depends(require_super_admin)],
) -> PricingOut:
    """Replace the whole pricing rule. Audit-logged with the before/after of
    every field that actually changed."""
    return await svc_update_pricing(db, admin=admin, payload=payload)


@router.post("/preview", response_model=PricingPreviewOut)
async def preview_pricing(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    payload: PricingPreviewIn,
) -> PricingPreviewOut:
    """What a gift of this size costs under the *saved* rule.

    CSRF-exempt by the documented read-only-POST exception — it evaluates the
    stored rule and writes nothing.
    """
    return await svc_preview_pricing(db, payload)
