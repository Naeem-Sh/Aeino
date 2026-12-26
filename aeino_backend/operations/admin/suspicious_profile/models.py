"""SuspiciousProfileFlag model — one row per (profile, ceremony) that tripped the rule.

A guest normally pays once per ceremony. Paying several separate times into the
same ceremony is the signal this table records: card testing, a host inflating
their own gift wall, or a stolen card being drained through one event page.

One row per (user_id, ceremony_id) — the row is UPDATED as the count grows, not
appended to, so the admin report shows one line per profile per ceremony with
the current tally rather than a growing pile of near-duplicates.
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class SuspiciousProfileFlag(Base, IntPK, TimestampMixin):
    __tablename__ = "suspicious_profile_flags"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Snapshot of the payer's phone when the flag was raised. Kept alongside the
    # FK so the report stays readable if the user later changes their number.
    phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    ceremony_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ceremonies.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Number of DISTINCT settled payment transactions this profile made into this
    # ceremony. A multi-honoree gift is one payment, so it counts once — see
    # crud_count_distinct_paid_payments.
    payment_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    # Sum of total_paid across those payments, in Rials. Gives the reviewer the
    # magnitude of the exposure without a second query.
    total_paid_rial: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")

    # Threshold snapshots — the values in force when the flag was raised /
    # escalated. Settings are live-editable, so without the snapshot a reviewer
    # cannot tell whether a row is stale or the rule simply changed under it.
    report_threshold: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    suspend_threshold: Mapped[int] = mapped_column(Integer, nullable=False, server_default="5")

    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Set when the auto-suspend threshold was crossed AND the user row was
    # actually suspended by this flag. Null on report-only flags.
    auto_suspended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # open | dismissed | confirmed
    #   open      — awaiting admin review (the default)
    #   dismissed — reviewed, legitimate (e.g. a family paying in instalments)
    #   confirmed — reviewed, abuse; the suspension stands / was applied manually
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="open", index=True
    )
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "ceremony_id", name="uq_suspicious_profile_user_ceremony"),
    )
