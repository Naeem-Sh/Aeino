"""Database access layer for the legal / agreement-document module (ADR 0026).

Per project rules: no return type hints on CRUD functions; select only the
columns needed; return mappings. The original_file BLOB is fetched only by the
dedicated download helper so the common metadata/content reads stay light.
"""

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import (
    AGREEMENT_STATUS_DRAFT,
    AGREEMENT_STATUS_PUBLISHED,
    AgreementDocument,
)

# Columns returned by the metadata/content reads (everything except the BLOB).
_DOC_COLS = (
    AgreementDocument.id,
    AgreementDocument.document_key,
    AgreementDocument.version_number,
    AgreementDocument.title,
    AgreementDocument.original_filename,
    AgreementDocument.original_mime,
    AgreementDocument.content_html,
    AgreementDocument.content_hash,
    AgreementDocument.status,
    AgreementDocument.published_at,
    AgreementDocument.created_by_admin_id,
    AgreementDocument.created_at,
    AgreementDocument.updated_at,
)


async def crud_get_active_agreement(db: AsyncSession, document_key: str):
    """Return the active (published, highest version_number) row for a key, or None."""
    stmt = (
        select(*_DOC_COLS)
        .where(
            AgreementDocument.document_key == document_key,
            AgreementDocument.status == AGREEMENT_STATUS_PUBLISHED,
        )
        .order_by(AgreementDocument.version_number.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_get_agreement_by_id(db: AsyncSession, agreement_id: int):
    """Return one agreement document's metadata + content_html (no BLOB), or None."""
    stmt = select(*_DOC_COLS).where(AgreementDocument.id == agreement_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_get_agreement_file(db: AsyncSession, agreement_id: int):
    """Return the original file BLOB + filename + mime for download, or None."""
    stmt = select(
        AgreementDocument.original_filename,
        AgreementDocument.original_mime,
        AgreementDocument.original_file,
    ).where(AgreementDocument.id == agreement_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_list_agreements(db: AsyncSession, document_key: str):
    """List all versions for a key (newest first), metadata + content_html, no BLOB."""
    stmt = (
        select(*_DOC_COLS)
        .where(AgreementDocument.document_key == document_key)
        .order_by(AgreementDocument.version_number.desc())
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_find_agreement_by_hash(db: AsyncSession, document_key: str, content_hash: str):
    """Return the id of a version of ``document_key`` with this exact content, or None.

    Identity check for import paths: the same body must never be carried in
    twice, so a redeploy that re-runs a data migration is a no-op.
    """
    stmt = (
        select(AgreementDocument.id)
        .where(
            AgreementDocument.document_key == document_key,
            AgreementDocument.content_hash == content_hash,
        )
        .limit(1)
    )
    return (await db.execute(stmt)).scalars().first()


async def crud_next_version_number(db: AsyncSession, document_key: str):
    """Return the next sequential version_number for a document_key (1-based)."""
    stmt = select(func.coalesce(func.max(AgreementDocument.version_number), 0)).where(
        AgreementDocument.document_key == document_key
    )
    current = (await db.execute(stmt)).scalar_one()
    return int(current) + 1


async def crud_insert_agreement(
    db: AsyncSession,
    *,
    document_key: str,
    version_number: int,
    title: str | None,
    original_filename: str,
    original_file: bytes,
    original_mime: str,
    content_html: str,
    content_hash: str,
    status: str,
    published_at=None,
    created_by_admin_id: int | None,
):
    """Insert one agreement-document row via an explicit keyword constructor.

    The constructor is spelled out field-by-field (never ``**data``) so ORM-managed
    columns (id, created_at, updated_at) stay unreachable from callers — closes the
    mass-assignment vector (cf. G-18). Returns the new row's id.
    """
    row = AgreementDocument(
        document_key=document_key,
        version_number=version_number,
        title=title,
        original_filename=original_filename,
        original_file=original_file,
        original_mime=original_mime,
        content_html=content_html,
        content_hash=content_hash,
        status=status,
        published_at=published_at,
        created_by_admin_id=created_by_admin_id,
    )
    db.add(row)
    await db.flush()
    return int(row.id)


async def crud_get_published_id_for_key(db: AsyncSession, document_key: str):
    """Return the id of the currently published row for a key, or None.

    Lean companion to ``crud_get_active_agreement`` for the publish transition —
    it only needs the prior published row's id to archive it, not its content.
    """
    stmt = (
        select(AgreementDocument.id)
        .where(
            AgreementDocument.document_key == document_key,
            AgreementDocument.status == AGREEMENT_STATUS_PUBLISHED,
        )
        .order_by(AgreementDocument.version_number.desc())
    )
    return (await db.execute(stmt)).scalars().first()


async def crud_set_agreement_status(
    db: AsyncSession, agreement_id: int, status: str, published_at=None
):
    """Transition one row's status (and stamp published_at on publish).

    Touches only the status/published_at columns — content columns are never in
    the update set, so the immutability of published text is enforced here by
    omission, not just by convention. Returns the number of rows updated.
    """
    values: dict[str, object] = {"status": status}
    if published_at is not None:
        values["published_at"] = published_at
    res = await db.execute(
        update(AgreementDocument).where(AgreementDocument.id == agreement_id).values(**values)
    )
    return res.rowcount


async def crud_delete_draft(db: AsyncSession, agreement_id: int):
    """Hard-delete a draft row. Drafts were never accepted, so no ceremony FKs
    them; the ``status='draft'`` guard makes deleting a published/archived row
    impossible even if a caller passes the wrong id. Returns rows deleted.
    """
    res = await db.execute(
        delete(AgreementDocument).where(
            AgreementDocument.id == agreement_id,
            AgreementDocument.status == AGREEMENT_STATUS_DRAFT,
        )
    )
    return res.rowcount
