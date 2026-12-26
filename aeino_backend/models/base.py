"""SQLAlchemy declarative base + common mixins."""

from datetime import datetime

from sqlalchemy import DateTime, Identity, Integer, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Project-wide declarative base."""


class IntPK:
    """Mixin: integer identity primary key (per CLAUDE.md model rules)."""

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True, index=True)


class TimestampMixin:
    """Mixin: created_at / updated_at."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
