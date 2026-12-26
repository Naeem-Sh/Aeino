"""Routers for site_content.

Two surfaces:
  * PUBLIC  ``GET /api/content/site`` — no auth. Flat key→value map the public
    frontend merges over its fallback registry. Guests hit this before login.
  * ADMIN   ``/api/admin/content/*`` — Content Studio: list + update. Every
    route needs super_admin (site copy is legal-adjacent, and Content Studio is
    a super-admin screen); updates additionally require CSRF and are
    audit-logged in the service layer.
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
from operations.admin.shared_schemas import MessageOkOut

from .schema import (
    SiteContentListOut,
    SiteContentPublicOut,
    SiteContentUpdate,
)
from .service import svc_list_content, svc_public_content, svc_update_content

# ─────────────── public ───────────────

public_router = APIRouter(prefix="/api/content", tags=["content"])


@public_router.get("/site", response_model=SiteContentPublicOut)
async def get_site_content(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> SiteContentPublicOut:
    return await svc_public_content(db)


# ─────────────── admin ───────────────

admin_router = APIRouter(
    prefix="/api/admin/content",
    tags=["admin.content"],
    dependencies=[Depends(get_admin_user), Depends(require_super_admin)],
)


@admin_router.get("/list", response_model=SiteContentListOut)
async def list_content(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> SiteContentListOut:
    return await svc_list_content(db)


@admin_router.patch(
    "/update",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def update_content(
    body: SiteContentUpdate,
    admin_user: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> MessageOkOut:
    await svc_update_content(
        db, key=body.key, value_fa=body.value_fa, admin_user_id=int(str(admin_user["id"]))
    )
    return MessageOkOut()
