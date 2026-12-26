"""Admin agreement-document router — /api/admin/agreement/* (ADR 0026, AG-2).

Auth model:
  - router-level: admin session + ``ceremony_agreement:can_view`` (read access)
  - upload / compose: + CSRF + ``ceremony_agreement:can_create``
  - publish / archive: + CSRF + super_admin (irreversible legal-text transitions)
  - delete-draft: + CSRF + ``ceremony_agreement:can_delete``
Every mutation is also audit-logged in the service layer.
"""

import io
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
    require_super_admin,
)
from operations.admin.shared_schemas import MessageOkOut
from operations.legal.models import AGREEMENT_KEY_HOSTING

from .schema import (
    AgreementComposeIn,
    AgreementListItem,
    AgreementOut,
    AgreementSourceOut,
    ContractPlaceholderOut,
)
from .service import (
    svc_archive_agreement,
    svc_compose_agreement,
    svc_delete_draft,
    svc_get_agreement,
    svc_get_agreement_file,
    svc_get_agreement_source,
    svc_list_agreements,
    svc_publish_agreement,
    svc_upload_agreement,
)

router = APIRouter(
    prefix="/api/admin/agreement",
    tags=["admin.agreement"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("ceremony_agreement", "can_view")),
    ],
)


@router.get("/placeholders", response_model=list[ContractPlaceholderOut])
async def list_contract_placeholders() -> list[ContractPlaceholderOut]:
    """Every parameter a contract body may reference.

    Static catalogue, no DB read: it is compiled into the same module the
    renderer substitutes from, so the table an admin writes against and the
    substitution that runs at signature time can never disagree.
    """
    from operations.legal.placeholders import GROUP_LABELS_FA, PLACEHOLDERS

    return [
        ContractPlaceholderOut(
            name=p.name,
            group=p.group,
            group_label=GROUP_LABELS_FA[p.group],
            label=p.label,
            source=p.source,
            sample=p.sample,
            required=p.required,
        )
        for p in PLACEHOLDERS
    ]


@router.get("/list", response_model=list[AgreementListItem])
async def list_agreements(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    document_key: Annotated[str, Query(min_length=1, max_length=64)] = AGREEMENT_KEY_HOSTING,
) -> list[AgreementListItem]:
    rows = await svc_list_agreements(db, document_key)
    return [AgreementListItem(**dict(r)) for r in rows]


@router.get("/get", response_model=AgreementOut)
async def get_agreement(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> AgreementOut:
    row = await svc_get_agreement(db, id)
    return AgreementOut(**dict(row))


@router.get("/source", response_model=AgreementSourceOut)
async def get_agreement_source(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> AgreementSourceOut:
    """Editable markdown source of one version — the seed for the next version."""
    row = await svc_get_agreement_source(db, id)
    return AgreementSourceOut(**row)


@router.post(
    "/upload",
    response_model=AgreementOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def upload_agreement(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    file: Annotated[UploadFile, File()],
    admin: Annotated[
        dict[str, object], Depends(require_admin_permission("ceremony_agreement", "can_create"))
    ],
    title: Annotated[str | None, Form(max_length=200)] = None,
    document_key: Annotated[str, Form(min_length=1, max_length=64)] = AGREEMENT_KEY_HOSTING,
) -> AgreementOut:
    """Upload a .docx → render to sanitized HTML → store as a new draft version."""
    file_bytes = await file.read()
    row = await svc_upload_agreement(
        db,
        admin=admin,
        filename=file.filename,
        content_type=file.content_type,
        file_bytes=file_bytes,
        title=title,
        document_key=document_key,
    )
    return AgreementOut(**dict(row))


@router.post(
    "/compose",
    response_model=AgreementOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def compose_agreement(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    payload: AgreementComposeIn,
    admin: Annotated[
        dict[str, object], Depends(require_admin_permission("ceremony_agreement", "can_create"))
    ],
) -> AgreementOut:
    """Author a new draft version from typed markdown (no Word round-trip)."""
    row = await svc_compose_agreement(
        db,
        admin=admin,
        title=payload.title,
        body_markdown=payload.body_markdown,
        document_key=payload.document_key,
    )
    return AgreementOut(**dict(row))


@router.put(
    "/publish",
    response_model=AgreementOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def publish_agreement(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(require_super_admin)],
    id: Annotated[int, Query(gt=0)],
) -> AgreementOut:
    row = await svc_publish_agreement(db, admin=admin, agreement_id=id)
    return AgreementOut(**dict(row))


@router.put(
    "/archive",
    response_model=AgreementOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def archive_agreement(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(require_super_admin)],
    id: Annotated[int, Query(gt=0)],
) -> AgreementOut:
    row = await svc_archive_agreement(db, admin=admin, agreement_id=id)
    return AgreementOut(**dict(row))


@router.delete(
    "/draft",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def delete_draft(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[
        dict[str, object], Depends(require_admin_permission("ceremony_agreement", "can_delete"))
    ],
    id: Annotated[int, Query(gt=0)],
) -> MessageOkOut:
    await svc_delete_draft(db, admin=admin, agreement_id=id)
    return MessageOkOut()


@router.get("/download-original")  # StreamingResponse (file download) — no response_model
async def download_original(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(gt=0)],
) -> StreamingResponse:
    """Download the original uploaded .docx for one version (admin-only)."""
    row = await svc_get_agreement_file(db, id)
    filename = str(row["original_filename"])
    # RFC 5987 filename* for the possibly-Persian original name, with an ASCII fallback.
    disposition = f"attachment; filename=\"agreement.docx\"; filename*=UTF-8''{quote(filename)}"
    headers = {
        "Content-Disposition": disposition,
        "Access-Control-Expose-Headers": "Content-Disposition",
    }
    return StreamingResponse(
        io.BytesIO(row["original_file"]),
        media_type=str(row["original_mime"]),
        headers=headers,
    )
