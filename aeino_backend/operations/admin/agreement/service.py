"""Service layer for admin agreement-document management (ADR 0026, AG-2).

Orchestrates the admin flow on top of the AG-1 foundation (model + read-CRUD +
pure transforms in ``operations/legal/``): validate an uploaded .docx, render it
to sanitized HTML, store an immutable ``draft`` row, then transition status
(publish / archive) or delete a never-accepted draft. Every state mutation is
recorded to AUDIT_LOG with the agreement id as resource.

Immutability invariant: no path here ever updates content columns — only the
status (+published_at on publish). The CRUD update helper enforces this by
omission, so a published agreement's text can never silently change.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.legal import crud as legal_crud
from operations.legal.models import (
    AGREEMENT_KEY_HOSTING,
    AGREEMENT_KEY_PRIVACY_POLICY,
    AGREEMENT_STATUS_ARCHIVED,
    AGREEMENT_STATUS_DRAFT,
    AGREEMENT_STATUS_PUBLISHED,
)
from operations.legal.service import compute_content_hash, docx_to_html, markdown_to_html

logger = logging.getLogger(__name__)

# Word .docx is an OOXML zip; .docm (macro-enabled) is rejected.
_ALLOWED_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_MACRO_MIME = "application/vnd.ms-word.document.macroEnabled.12"
_ZIP_MAGIC = b"PK\x03\x04"  # every OOXML file starts with the zip local-file header
_DEFAULT_MAX_UPLOAD_BYTES = 5_242_880  # fallback when the SYSTEM_SETTING row is absent (5 MB)
# Versions authored as text keep their markdown source under this mime, so the
# next version can be started from the current wording (svc_get_agreement_source).
_MARKDOWN_MIME = "text/markdown"

# Only document families something actually serves may receive new versions —
# a free-text key would create a document nobody reads and no host ever accepts.
_KNOWN_DOCUMENT_KEYS = frozenset({AGREEMENT_KEY_HOSTING, AGREEMENT_KEY_PRIVACY_POLICY})


def _validate_document_key(document_key: str) -> None:
    if document_key not in _KNOWN_DOCUMENT_KEYS:
        raise app_error(400, ErrorCode.VALIDATION, reason="unknown_document_key")


async def _max_upload_bytes(db: AsyncSession) -> int:
    """Read the operator-tunable upload ceiling (tier-1 SYSTEM_SETTING)."""
    from operations.admin.system_setting.crud import crud_get_setting

    row = await crud_get_setting(db, "legal.max_upload_bytes")
    value = row.get("value") if row else None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return _DEFAULT_MAX_UPLOAD_BYTES


def _validate_upload(
    filename: str | None, content_type: str | None, file_bytes: bytes, max_bytes: int
) -> None:
    """Reject anything that is not a plain (macro-free) .docx within the size cap."""
    name = (filename or "").lower()
    if name.endswith(".docm") or content_type == _MACRO_MIME:
        raise app_error(400, ErrorCode.AGREEMENT_INVALID_FILE, reason="macro_enabled_rejected")
    if not name.endswith(".docx"):
        raise app_error(400, ErrorCode.AGREEMENT_INVALID_FILE, reason="extension")
    # Browsers reliably send the docx mime; allow an empty content-type but never
    # a mismatching one. The magic-byte + extension gates remain the hard checks.
    if content_type and content_type != _ALLOWED_DOCX_MIME:
        raise app_error(400, ErrorCode.AGREEMENT_INVALID_FILE, reason="mime")
    if not file_bytes.startswith(_ZIP_MAGIC):
        raise app_error(400, ErrorCode.AGREEMENT_INVALID_FILE, reason="magic_bytes")
    if len(file_bytes) > max_bytes:
        raise app_error(413, ErrorCode.AGREEMENT_FILE_TOO_LARGE, max_bytes=max_bytes)


def _reject_placeholder_mistakes(content_html: str) -> None:
    """Refuse a body containing placeholder-shaped text that will never
    substitute — before it is ever inserted, not just flagged afterward.

    This is the fix for the incident that motivated it: an admin typed
    ``{{تاریخ روز}}`` instead of the real ``{signed_at_date}``, and every host
    read that literal text forever because nothing caught it before publish.
    """
    from operations.legal.rendering import find_placeholder_mistakes

    mistakes = find_placeholder_mistakes(content_html)
    if mistakes:
        raise app_error(400, ErrorCode.AGREEMENT_PLACEHOLDER_MISTAKE, mistakes=mistakes)


async def _audit(
    admin: dict[str, object], action: str, resource_id: int | None, metadata: dict[str, Any] | None
) -> None:
    """Best-effort AUDIT_LOG hook — never lets a logging failure break the action."""
    try:
        from operations.admin.audit.writer import record_admin_action

        await record_admin_action(
            actor_user_id=int(str(admin["id"])),
            actor_role=str(admin.get("role")),
            action=action,
            resource_type="agreement",
            resource_id=resource_id,
            metadata=metadata,
        )
    except Exception as err:  # pragma: no cover — defensive
        logger.warning("audit enqueue failed for %s: %s", action, err)


async def svc_list_agreements(db: AsyncSession, document_key: str = AGREEMENT_KEY_HOSTING) -> Any:
    """All versions for a document key, newest first (metadata + content_html)."""
    return await legal_crud.crud_list_agreements(db, document_key)


async def svc_get_agreement(db: AsyncSession, agreement_id: int) -> Any:
    """One version's metadata + rendered HTML (admin preview). 404 if missing."""
    row = await legal_crud.crud_get_agreement_by_id(db, agreement_id)
    if row is None:
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND)
    return row


async def svc_get_agreement_file(db: AsyncSession, agreement_id: int) -> Any:
    """Original .docx BLOB + filename + mime for download. 404 if missing."""
    row = await legal_crud.crud_get_agreement_file(db, agreement_id)
    if row is None:
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND)
    return row


async def svc_upload_agreement(
    db: AsyncSession,
    *,
    admin: dict[str, object],
    filename: str | None,
    content_type: str | None,
    file_bytes: bytes,
    title: str | None,
    document_key: str = AGREEMENT_KEY_HOSTING,
) -> Any:
    """Validate + render an uploaded .docx into a new immutable ``draft`` row.

    The draft is not active — publishing it (svc_publish_agreement) is a
    separate, super-admin step so a bad upload never auto-replaces live text.
    Also refused: a body containing placeholder-shaped text that will never
    substitute (``_reject_placeholder_mistakes``) — the draft is never created.
    """
    _validate_document_key(document_key)
    max_bytes = await _max_upload_bytes(db)
    _validate_upload(filename, content_type, file_bytes, max_bytes)
    try:
        content_html = docx_to_html(file_bytes)
    except Exception as err:
        # Valid zip header but not a real/parseable .docx → treat as invalid file.
        raise app_error(400, ErrorCode.AGREEMENT_INVALID_FILE, reason="conversion_failed") from err
    _reject_placeholder_mistakes(content_html)
    content_hash = compute_content_hash(content_html)
    version = await legal_crud.crud_next_version_number(db, document_key)
    new_id = await legal_crud.crud_insert_agreement(
        db,
        document_key=document_key,
        version_number=version,
        title=title,
        original_filename=filename or f"agreement_v{version}.docx",
        original_file=file_bytes,
        original_mime=content_type or _ALLOWED_DOCX_MIME,
        content_html=content_html,
        content_hash=content_hash,
        status=AGREEMENT_STATUS_DRAFT,
        published_at=None,
        created_by_admin_id=int(str(admin["id"])),
    )
    await _audit(admin, "agreement.uploaded", new_id, {"version": version, "filename": filename})
    return await legal_crud.crud_get_agreement_by_id(db, new_id)


async def svc_compose_agreement(
    db: AsyncSession,
    *,
    admin: dict[str, object],
    title: str | None,
    body_markdown: str,
    document_key: str = AGREEMENT_KEY_HOSTING,
) -> Any:
    """Author a new immutable ``draft`` version from typed/pasted markdown.

    Sibling of :func:`svc_upload_agreement` — same versioning, same sanitizer,
    same draft-then-publish gate, same placeholder-mistake rejection; only the
    source format differs. The markdown is kept verbatim as the "original
    file" so a later version can start from this wording without re-typing it.
    """
    _validate_document_key(document_key)
    body = body_markdown.strip()
    if not body:
        raise app_error(400, ErrorCode.VALIDATION, reason="empty_body")
    raw = body.encode("utf-8")
    max_bytes = await _max_upload_bytes(db)
    if len(raw) > max_bytes:
        raise app_error(413, ErrorCode.AGREEMENT_FILE_TOO_LARGE, max_bytes=max_bytes)

    content_html = markdown_to_html(body)
    # An all-markup body (e.g. only a <script> tag) sanitizes down to nothing —
    # publishing an empty agreement would leave hosts accepting a blank text.
    if not content_html.strip():
        raise app_error(400, ErrorCode.VALIDATION, reason="empty_after_sanitize")
    _reject_placeholder_mistakes(content_html)

    content_hash = compute_content_hash(content_html)
    version = await legal_crud.crud_next_version_number(db, document_key)
    new_id = await legal_crud.crud_insert_agreement(
        db,
        document_key=document_key,
        version_number=version,
        title=title,
        original_filename=f"{document_key}_v{version}.md",
        original_file=raw,
        original_mime=_MARKDOWN_MIME,
        content_html=content_html,
        content_hash=content_hash,
        status=AGREEMENT_STATUS_DRAFT,
        published_at=None,
        created_by_admin_id=int(str(admin["id"])),
    )
    await _audit(
        admin,
        "agreement.composed",
        new_id,
        {"version": version, "document_key": document_key, "chars": len(body)},
    )
    return await legal_crud.crud_get_agreement_by_id(db, new_id)


async def svc_get_agreement_source(db: AsyncSession, agreement_id: int) -> Any:
    """Return one version's editable markdown source, or None when it has none.

    Only text-authored (and seeded) versions carry markdown; a .docx version's
    BLOB is a binary Word file, so ``source_markdown`` is null there rather than
    a mojibake decode of the zip.
    """
    row = await legal_crud.crud_get_agreement_by_id(db, agreement_id)
    if row is None:
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND)
    source: str | None = None
    if str(row["original_mime"]) == _MARKDOWN_MIME:
        file_row = await legal_crud.crud_get_agreement_file(db, agreement_id)
        if file_row is not None:
            source = bytes(file_row["original_file"]).decode("utf-8", errors="replace")
    return {
        "id": int(row["id"]),
        "document_key": str(row["document_key"]),
        "version_number": int(row["version_number"]),
        "title": row["title"],
        "original_mime": str(row["original_mime"]),
        "source_markdown": source,
    }


async def svc_publish_agreement(
    db: AsyncSession, *, admin: dict[str, object], agreement_id: int
) -> Any:
    """Publish a draft: archive the prior published version (same key), then set
    this row published. Only one published version per key at any time.

    Concurrency note (accepted tradeoff): two admins publishing the same key
    simultaneously could briefly leave two published rows. The active-version
    read picks the highest version_number, so serving stays correct; with a
    single-operator economy this is not worth an advisory lock.
    """
    row = await legal_crud.crud_get_agreement_by_id(db, agreement_id)
    if row is None:
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND)
    if row["status"] != AGREEMENT_STATUS_DRAFT:
        raise app_error(409, ErrorCode.AGREEMENT_INVALID_STATE, current=str(row["status"]))

    document_key = str(row["document_key"])
    prior_id = await legal_crud.crud_get_published_id_for_key(db, document_key)
    if prior_id is not None and int(prior_id) != agreement_id:
        await legal_crud.crud_set_agreement_status(db, int(prior_id), AGREEMENT_STATUS_ARCHIVED)
    await legal_crud.crud_set_agreement_status(
        db, agreement_id, AGREEMENT_STATUS_PUBLISHED, published_at=datetime.now(UTC)
    )
    await _audit(
        admin,
        "agreement.published",
        agreement_id,
        {"archived_prior_id": int(prior_id) if prior_id is not None else None},
    )
    return await legal_crud.crud_get_agreement_by_id(db, agreement_id)


async def svc_archive_agreement(
    db: AsyncSession, *, admin: dict[str, object], agreement_id: int
) -> Any:
    """Take a published version offline (published → archived).

    After this there may be no active version for the key until a new one is
    published — a deliberate super-admin action, not a mistake to guard against.
    """
    row = await legal_crud.crud_get_agreement_by_id(db, agreement_id)
    if row is None:
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND)
    if row["status"] != AGREEMENT_STATUS_PUBLISHED:
        raise app_error(409, ErrorCode.AGREEMENT_INVALID_STATE, current=str(row["status"]))
    await legal_crud.crud_set_agreement_status(db, agreement_id, AGREEMENT_STATUS_ARCHIVED)
    await _audit(admin, "agreement.archived", agreement_id, None)
    return await legal_crud.crud_get_agreement_by_id(db, agreement_id)


async def svc_delete_draft(
    db: AsyncSession, *, admin: dict[str, object], agreement_id: int
) -> None:
    """Hard-delete a never-published draft. Published/archived rows are referenced
    by ceremonies (FK RESTRICT) and are legal records — deletion is refused.
    """
    row = await legal_crud.crud_get_agreement_by_id(db, agreement_id)
    if row is None:
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND)
    if row["status"] != AGREEMENT_STATUS_DRAFT:
        raise app_error(409, ErrorCode.AGREEMENT_INVALID_STATE, current=str(row["status"]))
    await legal_crud.crud_delete_draft(db, agreement_id)
    await _audit(admin, "agreement.draft_deleted", agreement_id, None)
