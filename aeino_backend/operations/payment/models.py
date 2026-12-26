"""SQLAlchemy models for the payment module.

PaymentTransaction supports three purposes (ADR 0020, ADR 0035):
  * purpose='gift'           — gift_id set, ceremony_id NULL
  * purpose='ceremony_setup' — ceremony_id set, gift_id NULL
  * purpose='invitation'     — ceremony_id set, gift_id NULL (many per ceremony)

The xor invariant is enforced at the service layer, not at the DB level
(no CHECK constraint for migration cheapness).
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin

PAYMENT_PURPOSE_GIFT = "gift"
PAYMENT_PURPOSE_CEREMONY_SETUP = "ceremony_setup"
# ADR 0035 — the fee a host pays to send the guest invitations. Like
# ceremony_setup it hangs off `ceremony_id`; unlike it, a ceremony can have many.
PAYMENT_PURPOSE_INVITATION = "invitation"

# Terminal success state of a transaction. Named because other modules gate on
# it (the invitation feature requires a verified setup fee — ADR 0035 §8) and a
# bare "verified" literal in a `where` clause is the kind of thing a rename
# leaves silently matching nothing.
PAYMENT_STATUS_VERIFIED = "verified"


class PaymentTransaction(Base, IntPK, TimestampMixin):
    __tablename__ = "payment_transactions"

    # purpose='gift' rows reference a gift; 'ceremony_setup' and 'invitation'
    # rows reference a ceremony. Exactly one of the two FK columns is set.
    purpose: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="gift", index=True
    )

    # gift_id is a loose reference by design — no FK, same as ceremony_id
    # below (ADR 0008/0016 §3: the payment module stays free of cross-module
    # FKs so it can be extracted to its own service later). It is also only
    # the *primary* gift for a multi-gift/co-contributor payment — the other
    # sibling gifts point back at this transaction via
    # ``gifts.payment_transaction_id`` without a matching ``gift_id`` here
    # (see gift/service.py svc_initiate_gift, step 7-8). Nothing in the
    # schema enforces either direction; svc_get_reconciliation checks the
    # primary-gift back-reference for drift.
    gift_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # ceremony_id is likewise a loose reference — no FK (ADR 0008/0016 §3).
    # Unlike gift_id, nothing on the other side is a proper FK either:
    # `ceremonies.setup_payment_transaction_id` *does* carry a real FK back
    # to this table, but the reverse column here was never meant to gain one.
    ceremony_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # gateway code: mock | zarinpal | idpay | nextpay
    gateway: Mapped[str] = mapped_column(String(30), nullable=False)
    gateway_authority: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    gateway_ref_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)

    idempotency_key: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True
    )

    # status: initiated | redirected | verified | failed
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="initiated")

    request_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    response_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)

    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
