"""SQLAlchemy models for the auth module: User and OtpRequest.

`users` holds the product identity only — host + guest, keyed by ``phone``.
Staff accounts moved to their own ``admin_users`` table (ADR 0039), so the
admin-only columns (email, password, TOTP, admin lockout) and the ``role``
column are gone from here: every remaining row is a host, and the host/guest
distinction is behavioural, not a column.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, SmallInteger, String, Text, func
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin
from models.types import EncryptedString

from .consent import GiftHistoryConsent


class User(Base, IntPK, TimestampMixin):
    __tablename__ = "users"

    phone: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    kyc_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="none")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    # Soft-suspend marker — distinct from is_active so we can keep audit trail visible
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suspended_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Encrypted at rest (EncryptedString) — never used in a WHERE/UNIQUE.
    iban: Mapped[str | None] = mapped_column(EncryptedString(255), nullable=True)
    bank_account_name: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Host identity fields (ADR 0020). national_id is unique among non-null
    # values — partial unique index lives on the DB side, not on the column
    # decorator, so existing rows with NULL coexist freely.
    national_id: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    host_identity_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # KYC — delegated to payment partner (ADR 0013)
    kyc_provider_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    kyc_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Push notifications — Expo device token, registered by the mobile app after login
    expo_push_token: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # ─────── Gift-history consent (ADR 0021) ───────
    # State machine guarding display of gifts a user paid BEFORE this account
    # row was registered. Stored as text so we can extend the enum without an
    # ALTER TYPE migration. Service-layer enforces allowed transitions.
    gift_history_consent: Mapped[GiftHistoryConsent] = mapped_column(
        SQLEnum(
            GiftHistoryConsent,
            name="gift_history_consent",
            native_enum=False,
            length=20,
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        nullable=False,
        default=GiftHistoryConsent.NOT_ASKED,
        server_default=GiftHistoryConsent.NOT_ASKED.value,
    )
    consent_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consent_revealed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class OtpRequest(Base, IntPK):
    __tablename__ = "otp_requests"

    phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
