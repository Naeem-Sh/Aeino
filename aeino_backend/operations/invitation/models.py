"""SQLAlchemy models for the invitation module.

``InvitationRecipient`` — one row per guest a host intends to invite.
``InvitationOrder``     — one row per paid send run (ADR 0035).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class InvitationRecipient(Base, IntPK, TimestampMixin):
    """A guest on one ceremony's invitation list.

    ``phone`` is stored canonicalized to E.164 by the service layer, which is
    what makes the ``(ceremony_id, phone)`` unique constraint mean what a host
    expects: the same subscriber typed as ``0912…`` and imported from a
    spreadsheet as ``+98912…`` is one guest, not two, and will not receive the
    invitation twice.
    """

    __tablename__ = "invitation_recipients"
    __table_args__ = (
        UniqueConstraint("ceremony_id", "phone", name="uq_invitation_recipient_ceremony_phone"),
    )

    ceremony_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ceremonies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # E.164 (+989XXXXXXXXX). Same width as notifications.recipient_phone.
    phone: Mapped[str] = mapped_column(String(20), nullable=False)

    # How the host entered this row: manual | excel | contacts. Kept because
    # it is the only signal that tells support whether a wrong number was typed
    # or imported — and it costs one column.
    source: Mapped[str] = mapped_column(String(20), nullable=False, server_default="manual")

    # pending | queued | sent | failed | skipped — see constants.STATUS_*.
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ─── dispatch state (ADR 0035) ───

    # The order that queued this row. SET NULL rather than CASCADE: an expired
    # order releases its recipients back to `pending` instead of deleting the
    # host's guest list.
    order_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("invitation_orders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Counts every attempt, successful or not, and is what `attempts_max` caps.
    attempt_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # ─── in-app delivery (ADR 0038) ───

    # The Aeino account this guest turned out to own, resolved by phone at
    # dispatch time and never before: a guest can register between being added
    # to the list and the send, and resolving early would miss them. NULL means
    # "no account when we sent" — the SMS was their only copy.
    #
    # SET NULL rather than CASCADE, for the same reason `order_id` is: deleting
    # an account must not delete a host's guest list.
    recipient_user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Set once, and the guard against a second copy: an SMS retry re-enters the
    # same code path, and the in-app message must not be duplicated per attempt.
    in_app_delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Stamped when the guest opens the message in their inbox. This is the only
    # read receipt Aeino has for an invitation — an SMS gives none (see the DLR
    # trigger) — which is why the host's list shows it beside the dispatch tick.
    in_app_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InvitationOrder(Base, IntPK, TimestampMixin):
    """One paid send run for one ceremony.

    Carries three things that must not drift after the host has paid: the exact
    message body they approved, the capacity they bought, and the price they
    were quoted. The body is stored rendered (ADR 0035 §3) so a later edit to
    the admin template cannot change what was agreed — only ``{guest_name}`` is
    substituted at dispatch time.
    """

    __tablename__ = "invitation_orders"

    ceremony_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ceremonies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # pending_payment | paid | sending | completed | expired
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending_payment", index=True
    )

    # ─── the approved message ───
    rendered_body: Mapped[str] = mapped_column(Text, nullable=False)
    body_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Which cascade layer produced the body, for support ("why did this ceremony
    # get the generic text?"). NULL means the generic or fallback template.
    template_ceremony_type_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ─── capacity ───
    # [{"size": int, "qty": int, "unit_price_rial": int}, …] — the catalogue as
    # it stood when the host bought, so a later price change cannot rewrite the
    # receipt.
    packages_json: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)
    credits_granted: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    credits_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    attempts_max: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    recipient_count_at_purchase: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )

    # ─── money (rials, integer — never a float on a payment path) ───
    base_fee_rial: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    packages_fee_rial: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    total_fee_rial: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    # The formula version that priced this order, or NULL when the simple
    # fallback did. Makes a disputed invoice reproducible.
    formula_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payment_transaction_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # ─── timeline ───
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatch_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    dispatch_finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
