"""Message template router — /api/admin/message-templates/*."""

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
from operations.admin.shared_schemas import MessageOkOut
from operations.ceremony.schema import CeremonyTypeOut
from operations.ceremony.service import svc_list_ceremony_types

from .schema import (
    MessageTemplateCreate,
    MessageTemplateListOut,
    MessageTemplateOut,
    MessageTemplatePreviewIn,
    MessageTemplatePreviewOut,
    MessageTemplateUpdate,
    PlaceholderCatalogueOut,
)
from .service import (
    svc_create_template,
    svc_delete_template,
    svc_get_placeholder_catalogue,
    svc_list_templates,
    svc_render_preview,
    svc_update_template,
)

router = APIRouter(
    prefix="/api/admin/message-templates",
    tags=["admin.message_templates"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("message_template", "can_view")),
    ],
)


def _client_ip(request: Request) -> str:
    # Trusted-proxy-aware resolver (net_utils) — never the spoofable leftmost XFF.
    from net_utils import client_ip

    return client_ip(request)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@router.get("/ceremony-types", response_model=list[CeremonyTypeOut])
async def list_ceremony_types_for_templates(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[CeremonyTypeOut]:
    """Active ceremony types for the template create/edit dropdown.

    Ceremony types have no admin management path (ADR 0027) so this reuses the
    same read service the public wizard uses — this router's own can_view gate
    is the only permission check, no ceremony_type RBAC entity needed.
    """
    return await svc_list_ceremony_types(db)


@router.get("/placeholders", response_model=PlaceholderCatalogueOut)
async def list_placeholders() -> PlaceholderCatalogueOut:
    """Placeholder reference for the template editor + the valid trigger codes.

    Static catalogue, no DB access — the router's own ``can_view`` gate is the
    only check needed.
    """
    return svc_get_placeholder_catalogue()


@router.get("/list", response_model=MessageTemplateListOut)
async def list_templates(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    ceremony_type_id: Annotated[int | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MessageTemplateListOut:
    return await svc_list_templates(db, ceremony_type_id, page=page, page_size=page_size)


@router.post(
    "/",
    response_model=MessageTemplateOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("message_template", "can_create")),
    ],
)
async def create_template(
    body: MessageTemplateCreate,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    request: Request,
) -> MessageTemplateOut:
    out = await svc_create_template(db, body, user_id=int(str(admin["id"])))
    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.message_template.created",
        resource_type="message_template",
        resource_id=int(str(out["id"])),
        request_method="POST",
        request_path="/api/admin/message-templates/",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={
            "trigger_code": body.trigger_code,
            "ceremony_type_id": body.ceremony_type_id,
        },
    )
    return MessageTemplateOut(**out)


@router.patch(
    "/",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("message_template", "can_edit")),
    ],
)
async def update_template(
    body: MessageTemplateUpdate,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    request: Request,
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_update_template(db, id, body, user_id=int(str(admin["id"])))
    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.message_template.updated",
        resource_type="message_template",
        resource_id=id,
        request_method="PATCH",
        request_path="/api/admin/message-templates/",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
        metadata={
            "body_changed": body.body_fa is not None,
            "is_active": body.is_active,
        },
    )
    return MessageOkOut()


@router.delete(
    "/",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("message_template", "can_delete")),
    ],
)
async def delete_template(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    request: Request,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_delete_template(db, id)
    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action="admin.message_template.deleted",
        resource_type="message_template",
        resource_id=id,
        request_method="DELETE",
        request_path="/api/admin/message-templates/",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=_request_id(request),
    )
    return MessageOkOut()


@router.post("/preview", response_model=MessageTemplatePreviewOut)
async def preview(
    body: MessageTemplatePreviewIn,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> MessageTemplatePreviewOut:
    """Render a body against sample data. Read-only POST — CSRF-exempt.

    Touches the DB only to resolve ``ceremony_type_id`` to its code; nothing is
    written and no template row is read.
    """
    out = await svc_render_preview(db, body)
    return MessageTemplatePreviewOut(**out)
