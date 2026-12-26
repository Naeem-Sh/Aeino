"""IdentitySuspension — a block keyed on an identifier, not on an account.

``User.suspended_at`` already freezes one account. That is not enough for the
thing an operator actually wants to stop: the *person*. A suspended host can
register a new account on a second SIM in a minute, and a fabricated ceremony
can be re-created naming the same principal characters from any account at all —
the beneficiaries' national IDs never belonged to a user row in the first place.

So the block is stored against the identifier itself:

* ``national_id`` — the durable civil identity. Blocks host-identity
  verification (nobody may become a host under it) and blocks the ID appearing
  as a principal character of a new ceremony.
* ``phone`` — the login key. Blocks OTP issuance, so the number cannot start a
  session even after the account row it pointed at is gone.

Rows are never deleted; a lift stamps ``lifted_at``. The partial unique index
therefore constrains only *active* blocks, leaving the full history of what was
suspended, by whom, and why — which is the record a disputed suspension is
argued from.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin

SUBJECT_NATIONAL_ID = "national_id"
SUBJECT_PHONE = "phone"

# Which admin checkbox produced the row. Purely descriptive — enforcement keys
# on `subject_type` — but it is what lets the ceremony surface show «کد ملی
# میزبان معلق شد» rather than an anonymous list of digits.
ORIGIN_HOST_NATIONAL_ID = "host_national_id"
ORIGIN_BENEFICIARY_NATIONAL_ID = "beneficiary_national_id"
ORIGIN_HOST_PHONE = "host_phone"


class IdentitySuspension(Base, IntPK, TimestampMixin):
    __tablename__ = "identity_suspensions"

    subject_type: Mapped[str] = mapped_column(String(20), nullable=False)
    # Wide enough for an E.164 phone (+98 + 10) and a 10-digit national id.
    subject_value: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    origin: Mapped[str] = mapped_column(String(30), nullable=False)

    # The ceremony the operator was looking at when they applied the block.
    # SET NULL rather than CASCADE: deleting a ceremony must not quietly lift a
    # suspension that was justified by it.
    ceremony_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ceremonies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # The account this identifier resolved to at suspension time, when there was
    # one. Beneficiary national IDs usually have none.
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )

    # True when applying THIS row is what set `User.suspended_at` — i.e. the
    # account was active beforehand. Lifting may thaw the account only in that
    # case: if the account was already frozen for an unrelated reason, this row
    # never owned that state and must not clear it.
    froze_account: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lifted_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )
    lift_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        # One ACTIVE block per identifier. A plain UniqueConstraint would also
        # collide with every historical lifted row, making re-suspension after a
        # lift impossible.
        Index(
            "uq_identity_suspension_active",
            "subject_type",
            "subject_value",
            unique=True,
            postgresql_where=text("lifted_at IS NULL"),
        ),
    )
