"""SQLAlchemy model for the legal module: AgreementDocument (ADR 0026).

A versioned, INSERT-only store for legal agreement texts (the ceremony-hosting
agreement in phase 1; ``document_key`` leaves room for Privacy/Refund policies
later without a second migration). Each published version is an immutable row:
content is never UPDATEd, only the ``status`` transitions
(draft → published → archived). A ceremony FKs the exact row the host accepted
plus a sha256 of the canonical HTML, so "which text did this host agree to" is
provable even after the active text changes.
"""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin

# Status values (app-layer enum, stored as String for migration cheapness).
AGREEMENT_STATUS_DRAFT = "draft"
AGREEMENT_STATUS_PUBLISHED = "published"
AGREEMENT_STATUS_ARCHIVED = "archived"

# document_key values. New legal-document types are new rows with a different
# key — no schema change needed.
AGREEMENT_KEY_HOSTING = "ceremony_hosting_agreement"
AGREEMENT_KEY_PRIVACY_POLICY = "privacy_policy"


class AgreementDocument(Base, IntPK, TimestampMixin):
    __tablename__ = "agreement_documents"

    # Document family — defaults to the hosting agreement; other keys reuse the
    # same table for future legal-document types (ADR 0026 sub-decision ث).
    document_key: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, server_default=AGREEMENT_KEY_HOSTING
    )
    # Sequential per document_key; the active version = highest published.
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Optional admin-facing label.
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Original uploaded artefact (kept for admin/host download + master record).
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_file: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    original_mime: Mapped[str] = mapped_column(String(128), nullable=False)

    # Sanitized, canonical HTML rendered from the original — what the host sees.
    content_html: Mapped[str] = mapped_column(Text, nullable=False)
    # sha256 hex of content_html — integrity anchor copied onto the ceremony.
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=AGREEMENT_STATUS_DRAFT
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_admin_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("admin_users.id"), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("document_key", "version_number", name="uq_agreement_key_version"),
    )
