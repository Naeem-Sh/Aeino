"""SQLAlchemy models for the settlement module.

State machine (Settlement.status):
    requested → processing → paid      (terminal — money sent)
                           ↘
                             failed    (terminal — host can re-request)

On failure the gifts in the failed settlement become unsettled again, so
the host can create a new request covering the same gifts.
"""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin
from models.types import EncryptedString


class Settlement(Base, IntPK, TimestampMixin):
    """One withdrawal request from a host for a specific ceremony.

    ``iban_snapshot`` and ``bank_account_name_snapshot`` are copied from the
    user record at request time so subsequent IBAN changes don't affect
    in-flight payouts.

    Money field (``amount``) = sum of gift.amount for all linked SettlementItems.
    Commission is already excluded — gift.amount is the net amount to the host.
    """

    __tablename__ = "settlements"

    host_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    # NULL for wallet-level withdrawals that span all ceremonies.
    ceremony_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ceremonies.id"), nullable=True, index=True
    )
    # Bank card used as withdrawal destination; NULL on older records that used User.iban.
    bank_card_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("bank_cards.id"), nullable=True, index=True
    )

    # status: requested | processing | paid | failed
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="requested", index=True
    )

    # Net amount to the host (Rials, integer — never floats).
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # Bank-info snapshots — de-coupled from live user record.
    # Encrypted at rest (EncryptedString) — never used in a WHERE/UNIQUE.
    iban_snapshot: Mapped[str] = mapped_column(EncryptedString(255), nullable=False)
    bank_account_name_snapshot: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Lifecycle timestamps
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Set by admin when manually processing or rejecting.
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class SettlementItem(Base, IntPK, TimestampMixin):
    """One gift included in a settlement.

    A gift can appear in multiple SettlementItem rows if an earlier settlement
    failed — only the service-layer query (unsettled = not in a non-failed
    settlement) prevents double-counting. There is intentionally no DB-level
    UNIQUE constraint on gift_id so failed-settlement items can be re-claimed.
    """

    __tablename__ = "settlement_items"

    settlement_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("settlements.id"), nullable=False, index=True
    )
    # No UNIQUE — see class docstring.
    gift_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("gifts.id"), nullable=False, index=True
    )
    # Snapshot of gift.amount at settlement creation time.
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)


class BalanceSnapshot(Base, IntPK):
    """Daily balance snapshot for ceremony dashboard charts.

    Computed once per day by the scheduler for every active ceremony.
    UI reads these rows to render the balance-over-time chart without
    hitting the full NOT-EXISTS subquery on every page load.
    """

    __tablename__ = "balance_snapshots"
    __table_args__ = (
        UniqueConstraint("ceremony_id", "snapshot_date", name="uq_balance_snapshot_ceremony_date"),
    )

    ceremony_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ceremonies.id"), nullable=False, index=True
    )
    # The calendar date this snapshot covers (UTC midnight).
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    # All amounts in Rials (integers, never floats).
    total_paid_rial: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    total_settled_rial: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    available_rial: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")

    # Count of paid gifts included in total_paid_rial.
    gift_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
