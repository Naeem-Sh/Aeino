"""Admin invitation-pricing router — /api/admin/invitation-pricing/*.

Auth model (identical to the gift pricing router):
  - router-level: admin session + super_admin, on every route. These keys are
    withheld from /api/admin/settings/list, so this read is the only way to
    them; it belongs with the editor that owns them.
  - update: + CSRF — it changes what every host is charged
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

from .schema import (
    InvitationPricingOut,
    InvitationPricingUpdate,
)
from .service import (
    svc_get_invitation_pricing,
    svc_update_invitation_pricing,
)

router = APIRouter(
    prefix="/api/admin/invitation-pricing",
    tags=["admin.invitation_pricing"],
    dependencies=[Depends(get_admin_user), Depends(require_super_admin)],
)


@router.get("", response_model=InvitationPricingOut)
async def get_invitation_pricing(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> InvitationPricingOut:
    return await svc_get_invitation_pricing(db)


@router.put(
    "",
    response_model=InvitationPricingOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def update_invitation_pricing(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    payload: InvitationPricingUpdate,
    admin: Annotated[dict[str, object], Depends(require_super_admin)],
) -> InvitationPricingOut:
    """Replace both settings. Audit-logged with the before/after of every
    field that actually changed."""
    return await svc_update_invitation_pricing(db, admin=admin, payload=payload)
