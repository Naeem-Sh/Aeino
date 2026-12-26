"""SQLAlchemy model for KYC verification requests."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class KycRequest(Base, IntPK, TimestampMixin):
    """Tracks one KYC verification attempt per user per provider call.

    State machine: pending → verified | rejected (both terminal).

    The user.kyc_status column is the authoritative current state.
    KycRequest rows form the audit trail of every provider interaction.
    Multiple rows per user are possible (retry after rejection).
    """

    __tablename__ = "kyc_requests"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # 'mock' | 'zarinpal' | 'idpay'
    provider_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )  # pending | verified | rejected
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # JSON snapshots — sanitized before storage (no secrets, no full PAN).
    request_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    webhook_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
