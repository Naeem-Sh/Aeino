"""SiteContent ORM model — editable user-facing copy for the public surface.

One row per user-facing string on the public site. This is the independent
content store (separate from SYSTEM_SETTING) that powers the admin Content Studio:
copy is grouped by ``page`` (plus a ``shared`` bucket for strings reused across
pages) and by ``context`` (inline / modal / toast / input), and the ``key`` is the
stable identifier the public frontend reads via ``useContent(key)``.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class SiteContent(Base):
    __tablename__ = "site_content"

    # The stable content key the frontend reads (e.g. "landing.tagline",
    # "gift.guest.contribute_cta"). Mirrors the former i18n / SYSTEM_SETTING key
    # so the migration is behaviour-preserving.
    key: Mapped[str] = mapped_column(String(160), primary_key=True)

    # Which public page this string belongs to ("landing", "gift_form", …), or
    # "shared" when the same string is used on 2+ pages.
    page: Mapped[str] = mapped_column(String(48), nullable=False, index=True)

    # Sub-group within a page (usually the key's first segment) for admin nav.
    section: Mapped[str] = mapped_column(String(48), nullable=False)

    # Where the string renders: inline | modal | toast | input. Drives how the
    # admin shadow-editor reveals it (a modal string needs its modal opened).
    context: Mapped[str] = mapped_column(String(16), nullable=False, default="inline")

    # True when the string is used across multiple pages (page == "shared").
    is_shared: Mapped[bool] = mapped_column(nullable=False, default=False)

    # Short admin-facing description (the key leaf by default).
    label_fa: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    # The rendered Persian copy — the only field the admin edits.
    value_fa: Mapped[str] = mapped_column(Text, nullable=False)

    # Display order within a (page, section) group.
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # timezone=True (project-wide convention): the defaults below are tz-aware, and
    # a naive TIMESTAMP column makes asyncpg reject them at bind time.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(tz=UTC),
        onupdate=lambda: datetime.now(tz=UTC),
        server_default="now()",
    )
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (Index("ix_site_content_page_section", "page", "section"),)
