"""CeremonyReport ORM model — a problem report filed against one ceremony.

Anyone who can reach a ceremony page can file one: a guest who suspects the
event is fake, a relative who says the host is not who they claim to be, a
person whose name is on the page without their consent. The reporter proves
control of a phone number via OTP before the row is written (see
``service.svc_create_report``) — a report costs an SMS round-trip, which is what
keeps the admin queue from becoming an anonymous-abuse channel.

The row is deliberately NOT a support ticket: a ticket is a conversation the
reporter expects an answer to, while this is a one-way accusation that routes to
the ceremony surface in the admin panel and can end in a suspension.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class CeremonyReport(Base, IntPK, TimestampMixin):
    __tablename__ = "ceremony_reports"

    ceremony_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ceremonies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Snapshot of the code the reporter actually typed. short_code is stable once
    # minted, but keeping it here means the report still reads correctly if the
    # ceremony row is ever archived out from under the admin queue.
    ceremony_short_code: Mapped[str] = mapped_column(String(10), nullable=False)

    # Set only when the reporter happened to be logged in. A report is valid
    # without it — the OTP-verified phone below is the identity that matters.
    reporter_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Normalized E.164, always OTP-verified at insert time.
    reporter_phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    description: Mapped[str] = mapped_column(Text, nullable=False)

    # new | reviewing | resolved | rejected
    #   new       — in the admin queue, drives the alarm badge
    #   reviewing — an admin has opened it and is working the case
    #   resolved  — acted on (usually alongside a suspension)
    #   rejected  — reviewed, no substance
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="new", index=True
    )

    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        # The admin list is «open reports, newest first» and the per-phone rate
        # limit counts recent rows for one number — both are covered here.
        Index("ix_ceremony_reports_status_created", "status", "created_at"),
        Index("ix_ceremony_reports_phone_created", "reporter_phone", "created_at"),
    )
