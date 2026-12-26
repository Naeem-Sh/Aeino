"""Audit log model — append-only record of every API request and admin action."""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK


class AuditLog(Base, IntPK):
    __tablename__ = "audit_logs"

    # Actor — null for unauthenticated requests. Since staff moved to their own
    # table (ADR 0039), actor_user_id is no longer globally unique: actor_type
    # ('host' | 'admin' | 'system') says which id space actor_user_id points into.
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    actor_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Action / resource — set explicitly by service layer for important events;
    # left blank for generic request logging (path + method are enough)
    action: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    resource_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resource_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Request context
    request_method: Mapped[str] = mapped_column(String(10), nullable=False)
    request_path: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    query_string: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    # Outcome
    status_code: Mapped[int] = mapped_column(SmallInteger, nullable=False, index=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    # Sanitized payload (passwords/tokens/codes redacted)
    request_body: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    response_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    # Error info for failed requests
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (
        Index("idx_audit_actor_time", "actor_user_id", "created_at"),
        Index("idx_audit_path_time", "request_path", "created_at"),
        Index("idx_audit_status_time", "status_code", "created_at"),
    )


class LoginEvent(Base, IntPK):
    """Specialized log for login / logout / IP-change events.

    Duplicates some fields with audit_logs but lets the User Detail page
    show a focused login history without scanning the full audit table.
    """

    __tablename__ = "login_events"

    # user_id points into users (host) or admin_users (admin) — see actor_type.
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    actor_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    # event_type values:
    #   host.login_request_otp, host.login_verify_otp, host.logout
    #   admin.login_password_ok, admin.login_password_fail, admin.login_totp_ok,
    #   admin.login_totp_fail, admin.logout, admin.session_revoked, admin.ip_mismatch
    success: Mapped[bool] = mapped_column(nullable=False, server_default="true")
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    metadata_json: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (Index("idx_login_user_time", "user_id", "created_at"),)
