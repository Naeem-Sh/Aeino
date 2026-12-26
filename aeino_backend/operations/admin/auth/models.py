"""SQLAlchemy models for the admin identity boundary (ADR 0039).

Admin staff live in their own table, `admin_users`, keyed by ``email`` — a hard
security boundary separate from the product ``users`` table (host + guest). The
two worlds share no row: an admin who also wants to host a ceremony holds two
independent accounts (email here, phone in ``users``). This closes the OTP hole
where an admin's phone could mint a host session on the admin identity row.

`AdminInvitation` lives here too (moved out of ``operations.auth.models`` by the
same ADR): it is an admin-only artifact and its FKs point at ``admin_users``.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base, IntPK, TimestampMixin

if TYPE_CHECKING:
    from operations.admin.rbac.models import AccessGroupMember


class AdminUser(Base, IntPK, TimestampMixin):
    """Aeino staff account. Login is email + password + TOTP (see admin auth)."""

    __tablename__ = "admin_users"

    # ─────── Identity & login ───────
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    force_password_change: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    # 'admin' | 'super_admin' | 'support' — admin-only role space, distinct from
    # the product side where host/guest is behavioural, not columnar.
    role: Mapped[str] = mapped_column(String(30), nullable=False)

    # Informational only — NOT a login key, NOT unique (unlike users.phone).
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suspended_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ─────── TOTP enrollment / verification state ───────
    totp_secret_encrypted: Mapped[str | None] = mapped_column(String(500), nullable=True)
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    totp_recovery_codes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    totp_failed_attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="0"
    )
    totp_locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    totp_lockout_count_24h: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="0"
    )
    force_totp_enroll: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    # ─────── Login lockout / failed-attempt counters ───────
    admin_failed_logins: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="0"
    )
    admin_login_locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Relationships — populated by string ref to avoid circular imports
    access_group_memberships: Mapped[list["AccessGroupMember"]] = relationship(
        back_populates="admin_user",
        cascade="all, delete-orphan",
        lazy="noload",
    )


class AdminInvitation(Base, IntPK, TimestampMixin):
    """One-time invitation token for new admin onboarding.

    Created when a super_admin invites a new admin. Carries a single-use
    token consumed by the activation endpoint (POST /api/admin/auth/activate).
    """

    __tablename__ = "admin_invitations"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("admin_users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invited_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("admin_users.id", ondelete="CASCADE"), nullable=False
    )
