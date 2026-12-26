"""IP blocklist ORM model."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class IpBlocklist(Base):
    __tablename__ = "ip_blocklist"

    ip: Mapped[str] = mapped_column(String(45), primary_key=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    blocked_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=lambda: datetime.now(tz=UTC),
        server_default="now()",
    )
    blocked_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)

    __table_args__ = (Index("ix_ip_blocklist_expires_at", "expires_at"),)
