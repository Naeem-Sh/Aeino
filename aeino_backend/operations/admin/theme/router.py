"""Theme configuration routers.

Two routers are exported:
  theme_public_router  — GET /api/theme.css (no auth, text/css, CDN-cacheable)
  theme_admin_router   — GET /api/admin/theme/preview + PATCH /api/admin/theme
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)

from .schema import (
    CeremonyPalettePatchIn,
    CeremonyPalettesOut,
    ThemePatchIn,
    ThemePreviewOut,
)
from .service import (
    svc_get_palettes,
    svc_get_theme_css,
    svc_get_theme_preview,
    svc_patch_palette,
    svc_patch_theme,
)

# ── Public CSS endpoint (no auth) ────────────────────────────────────────────

theme_public_router = APIRouter(tags=["theme"])


@theme_public_router.get(
    "/api/theme.css",  # no response_model — plain text/css response
)
async def get_theme_css(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    css = await svc_get_theme_css(db)
    return Response(
        content=css,
        media_type="text/css",
        headers={"Cache-Control": "public, max-age=60"},
    )


# ── Admin endpoints (admin auth + CSRF on mutations) ─────────────────────────

theme_admin_router = APIRouter(
    prefix="/api/admin/theme",
    tags=["admin.theme"],
    dependencies=[Depends(get_admin_user)],
)


@theme_admin_router.get(
    "/preview",
    response_model=ThemePreviewOut,
    dependencies=[Depends(require_admin_permission("theme_config", "can_view"))],
)
async def get_theme_preview(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, str]:
    return await svc_get_theme_preview(db)


@theme_admin_router.patch(
    "",
    response_model=None,  # 204 No Content — no response body
    status_code=204,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("theme_config", "can_edit")),
    ],
)
async def patch_theme(
    payload: ThemePatchIn,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
) -> Response:
    request_id = request.headers.get("X-Request-Id", "")
    await svc_patch_theme(
        db,
        payload.model_dump(exclude_unset=True),
        actor_user_id=int(admin["id"]),  # type: ignore[call-overload]
        actor_role=str(admin.get("role", "admin")),
        ip_address=request.client.host if request.client else "",
        user_agent=request.headers.get("User-Agent", ""),
        request_id=request_id,
    )
    return Response(status_code=204)


# ── Ceremony-type palettes ───────────────────────────────────────────────────


@theme_admin_router.get(
    "/palettes",
    response_model=CeremonyPalettesOut,
    dependencies=[Depends(require_admin_permission("theme_config", "can_view"))],
)
async def get_ceremony_palettes(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, dict[str, str]]:
    return await svc_get_palettes(db)


@theme_admin_router.patch(
    "/palette",
    response_model=None,  # 204 No Content — no response body
    status_code=204,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("theme_config", "can_edit")),
    ],
)
async def patch_ceremony_palette(
    payload: CeremonyPalettePatchIn,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
) -> Response:
    request_id = request.headers.get("X-Request-Id", "")
    updates = payload.model_dump(exclude_unset=True)
    mode = str(updates.pop("mode"))
    await svc_patch_palette(
        db,
        mode,
        updates,
        actor_user_id=int(admin["id"]),  # type: ignore[call-overload]
        actor_role=str(admin.get("role", "admin")),
        ip_address=request.client.host if request.client else "",
        user_agent=request.headers.get("User-Agent", ""),
        request_id=request_id,
    )
    return Response(status_code=204)
