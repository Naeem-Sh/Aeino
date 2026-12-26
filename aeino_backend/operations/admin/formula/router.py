"""Formula management router — /api/admin/formulas/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
)
from operations.admin.shared_schemas import MessageOkOut

from .engine import ALL_CONTEXTS, SAFE_FUNCTIONS, default_sample_for_context
from .schema import (
    FormulaContextEntry,
    FormulaContextsOut,
    FormulaPreviewIn,
    FormulaPreviewOut,
    FormulaTemplateCreate,
    FormulaTemplateOut,
    FormulaTemplateUpdate,
    FormulaVersionCreate,
    FormulaVersionOut,
)
from .service import (
    svc_activate_version,
    svc_create_template,
    svc_create_version,
    svc_list_templates,
    svc_list_versions,
    svc_preview,
    svc_update_template,
)

router = APIRouter(
    prefix="/api/admin/formulas",
    tags=["admin.formula"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("formula", "can_view")),
    ],
)


@router.get("/templates", response_model=list[FormulaTemplateOut])
async def list_templates(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[FormulaTemplateOut]:
    rows = await svc_list_templates(db)
    return [
        FormulaTemplateOut(
            id=int(r["id"]),
            code=str(r["code"]),
            label_fa=str(r["label_fa"]),
            description_fa=r.get("description_fa"),
            is_active=bool(r["is_active"]),
            context_keys=list(r["context_keys"]),
            current_version_number=r.get("current_version_number"),
            current_expression=r.get("current_expression"),
            versions_count=int(r.get("versions_count") or 0),
        )
        for r in rows
    ]


@router.post(
    "/templates",
    response_model=FormulaTemplateOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("formula", "can_create")),
    ],
)
async def create_template(
    body: FormulaTemplateCreate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> FormulaTemplateOut:
    tpl = await svc_create_template(db, body)
    return FormulaTemplateOut(
        id=int(tpl["id"]),
        code=str(tpl["code"]),
        label_fa=str(tpl["label_fa"]),
        is_active=True,
        context_keys=list(tpl["context_keys"]),
    )


@router.patch(
    "/templates",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("formula", "can_edit")),
    ],
)
async def update_template(
    body: FormulaTemplateUpdate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_update_template(
        db, id, body
    )  # xf2: ignore — formula templates are global admin resources, no tenant scope
    return MessageOkOut()


@router.get("/versions", response_model=list[FormulaVersionOut])
async def list_versions(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    template_id: Annotated[int, Query(...)] = 0,
) -> list[FormulaVersionOut]:
    rows = await svc_list_versions(db, template_id)
    return [FormulaVersionOut(**r) for r in rows]


@router.post(
    "/versions",
    response_model=FormulaVersionOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("formula", "can_create")),
    ],
)
async def create_version(
    body: FormulaVersionCreate,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    template_id: Annotated[int, Query(...)] = 0,
) -> FormulaVersionOut:
    v = await svc_create_version(db, template_id, body, int(str(admin["id"])))
    return FormulaVersionOut(**v)


@router.post(
    "/versions/activate",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("formula", "can_edit")),
    ],
)
async def activate_version(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    template_id: Annotated[int, Query(...)] = 0,
    version_id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_activate_version(db, template_id, version_id)
    return MessageOkOut()


@router.post(
    "/preview",
    response_model=FormulaPreviewOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def preview_formula(body: FormulaPreviewIn) -> FormulaPreviewOut:
    out = await svc_preview(body)
    return FormulaPreviewOut(**out)


@router.get("/contexts", response_model=FormulaContextsOut)
async def list_contexts() -> FormulaContextsOut:
    """Describe every defined formula template context for the UI."""
    return FormulaContextsOut(
        contexts={
            code: FormulaContextEntry(
                variables={k: ctx[k].__name__ for k in ctx},
                sample=default_sample_for_context(code),
            )
            for code, ctx in ALL_CONTEXTS.items()
        },
        safe_functions=sorted(SAFE_FUNCTIONS.keys()),
    )
