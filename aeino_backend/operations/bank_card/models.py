"""SQLAlchemy model for BankCard — host's receiving account for gift settlements.

The `sheba_encrypted` column stores the SHEBA encrypted at rest via
`security.encrypt_sheba` (secret_key-derived, nonce-per-value). Every read
goes through `security.decrypt_sheba`, which passes a legacy plaintext row
through unchanged so the encryption rolled forward without a data migration.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class BankCard(Base, IntPK, TimestampMixin):
    __tablename__ = "bank_cards"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )

    # Last 4 digits of the card PAN — non-sensitive, used for display.
    card_last_4: Mapped[str] = mapped_column(String(4), nullable=False)

    # SHEBA encrypted at rest (IR + 24 chars = 26 when decrypted). Written via
    # security.encrypt_sheba; read via security.decrypt_sheba. 255 chars leaves
    # room for the base64(nonce + ciphertext) envelope.
    sheba_encrypted: Mapped[str] = mapped_column(String(255), nullable=False)

    # Holder name — must match the host's full_name per Shaparak rule.
    holder_name: Mapped[str] = mapped_column(String(100), nullable=False)

    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    # Set when the card row passes basic format validation in step3.
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Set when Shaparak owner-name match succeeds. In MVP this is a placeholder
    # toggled by the host (or by an admin override). When the Shaparak API
    # lands, the service replaces the toggle with a real lookup.
    sheba_owner_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
