"""SQLAlchemy model for admin-initiated refund requests.

Two-step logic (configured via system_setting refund.auto_approval_threshold_rial):
  - gift.total_paid <= threshold  →  auto-approved (status='approved', gift immediately refunded)
  - gift.total_paid >  threshold  →  pending_approval (requires second admin approval)

State machine:
    pending_approval → approved  (terminal — gift.status set to 'refunded')
                     ↘
                       rejected  (terminal — gift stays 'paid'; can re-initiate)
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class RefundRequest(Base, IntPK, TimestampMixin):
    __tablename__ = "refund_requests"

    __table_args__ = (
        # Only one *active* (pending_approval/approved) refund per gift — a
        # rejected request must not block re-initiation (see module docstring
        # state machine). A blanket unique(gift_id) would reject the re-insert
        # once a prior request for the same gift was rejected, so the DB
        # constraint has to mirror the service-layer invariant, not exceed it.
        Index(
            "ux_refund_requests_gift_id_active",
            "gift_id",
            unique=True,
            postgresql_where=text("status IN ('pending_approval', 'approved')"),
        ),
    )

    # The gift being refunded — see __table_args__ for the active-only uniqueness.
    gift_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("gifts.id"), nullable=False, index=True
    )
    # Snapshot of gift.total_paid at request time (the amount to be returned to the payer).
    amount_snapshot: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # status: pending_approval | approved | rejected
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending_approval", index=True
    )

    reason: Mapped[str] = mapped_column(Text, nullable=False)

    requested_by_admin_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_users.id"), nullable=False
    )
    approved_by_admin_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("admin_users.id"), nullable=True
    )

    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
