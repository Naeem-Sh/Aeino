"""Formula template + version models."""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base, IntPK, TimestampMixin

if TYPE_CHECKING:
    pass


class FormulaTemplate(Base, IntPK, TimestampMixin):
    __tablename__ = "formula_templates"

    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    label_fa: Mapped[str] = mapped_column(String(160), nullable=False)
    description_fa: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    # context_keys is informational here — engine.ALL_CONTEXTS is the source of truth
    context_keys_json: Mapped[list[object] | None] = mapped_column(JSONB, nullable=True)

    versions: Mapped[list["FormulaVersion"]] = relationship(
        back_populates="template", cascade="all, delete-orphan", lazy="noload"
    )


class FormulaVersion(Base, IntPK):
    __tablename__ = "formula_versions"

    template_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("formula_templates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    expression: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", index=True
    )
    # Actor FK → admin_users (ADR 0039) — a formula version is authored by staff.
    created_by_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_users.id"), nullable=False
    )

    from datetime import datetime as _dt

    from sqlalchemy import DateTime, func

    created_at: Mapped[_dt] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    template: Mapped["FormulaTemplate"] = relationship(back_populates="versions", lazy="noload")

    __table_args__ = (UniqueConstraint("template_id", "version_number", name="uq_formula_version"),)
