"""SQLAlchemy model for the Gift entity. See DOMAIN_MODEL §5.4 and ADR 0018."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    desc,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class Gift(Base, IntPK, TimestampMixin):
    """One row per attempt to send a gift to a ceremony.

    Money fields are BigInteger Rials — never floats. ``total_paid =
    amount + commission_amount`` is enforced at the service layer (no
    DB-level CHECK constraint, since the rule may change with new commission
    formulas in the future).
    """

    __tablename__ = "gifts"

    ceremony_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ceremonies.id"), nullable=False, index=True
    )
    # Nullable to support the orphan-gift scenario from ADR 0021 § P1: a guest
    # could pay before a User row exists, with the linkage hook attaching the
    # row once OTP creates the account. Today's flow always sets this at
    # creation time; nullability is forward-compatibility.
    payer_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True, index=True
    )
    # Snapshot of the payer's phone at gift-creation time. Stays stable even if
    # the user later changes their phone number, and is the join key the
    # gift-history-consent linkage (ADR 0021) uses to attach orphan rows to a
    # late-arriving user account.
    payer_phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # Display name on the gift — defaults to payer.full_name in proxy=False
    # gifts; replaced with the third party's name otherwise.
    honoree_name: Mapped[str] = mapped_column(String(200), nullable=False)
    honoree_phone: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    is_proxy_gift: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    # Money
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    commission_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    total_paid: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # Snapshot of co-contributor phone numbers at gift-creation time.
    # JSON-encoded list e.g. '["09123456789","09198765432"]'. NULL when no
    # co-contributors were supplied. Stored as text — no SQL filtering needed.
    co_contributor_phones: Mapped[str | None] = mapped_column(Text, nullable=True)

    # status: pending | paid | failed | refunded
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending", index=True
    )

    # Loose link to payment_transactions.id — no FK constraint (ADR 0016 §3).
    payment_transaction_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Lifecycle timestamps
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Short reason / code from the gateway when status='failed'.
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # crud_list_gifts_for_host filters on ceremony_id + status and sorts by
    # created_at desc — the host's per-ceremony gift list, the most-hit table
    # view in the dashboard. Composite index matches filter + sort so it
    # stays an index scan instead of a full sort as gifts accumulate.
    __table_args__ = (
        Index(
            "ix_gifts_ceremony_id_status_created_at",
            "ceremony_id",
            "status",
            desc("created_at"),
        ),
    )
