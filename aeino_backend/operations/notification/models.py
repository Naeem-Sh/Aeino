"""SQLAlchemy models for the notification module.

Owned tables here:
  - Notification    — log of SMS dispatches (one row per attempted send)
  - MessageTemplate — admin-managed Persian templates (re-exported by
                      admin/message_template_mgmt/models.py)

The template selection cascade is:
    template (ceremony_type, trigger) > template (NULL ceremony_type, trigger)
                                      > python constant (templates.py)

Message text is admin-owned end to end — hosts and guests have no way to
author or override a message body.

See ADR 0017 for the design rationale.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin

# status values for Notification.status
NOTIFICATION_STATUS_PENDING = "pending"
NOTIFICATION_STATUS_SENT = "sent"
NOTIFICATION_STATUS_FAILED = "failed"
NOTIFICATION_STATUS_DEAD_LETTER = "dead_letter"

# channel values for Notification.channel.
#
# `in_app` rows are not sent anywhere — they are written already `sent` and the
# user reads them from the inbox (ADR 0038). Keeping them in this table rather
# than in a second one is what makes «دعوت‌نامه‌ها و پیام‌ها» a single ordered
# list: an SMS the user received and an invitation delivered inside the app are
# the same thing from their side, and support reads one log either way.
NOTIFICATION_CHANNEL_SMS = "sms"
NOTIFICATION_CHANNEL_IN_APP = "in_app"


class Notification(Base, IntPK, TimestampMixin):
    """Delivery log — one row per attempted SMS send. See DOMAIN_MODEL §5.12."""

    __tablename__ = "notifications"

    # Nullable because honoree (third-party in proxy gifts) often has no User row.
    recipient_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True, index=True
    )
    recipient_phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # Loose FK — gift module may land after notification module in some flows.
    gift_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ceremony_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Trigger code: gift_paid.payer | gift_paid.host | gift_paid.honoree
    trigger_code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)

    # channel: sms | in_app. Reserved for future email/push.
    channel: Mapped[str] = mapped_column(String(20), nullable=False, server_default="sms")

    body: Mapped[str] = mapped_column(Text, nullable=False)

    # When the recipient opened this message in the app. Only `in_app` rows are
    # ever counted as unread: an `sms` row already reached the handset, so
    # stamping it would be a claim we cannot make — and leaving every historical
    # SMS unread would have greeted each user with a badge of dozens on the day
    # the inbox shipped. `sms` rows are listed as history, never counted.
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # status: pending | sent | failed
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")

    provider_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Scheduler picks this row for retry when next_retry_at <= now AND status='failed'.
    # NULL means "no retry scheduled" (either not yet failed, or already dead_letter).
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )


class MessageTemplate(Base, IntPK, TimestampMixin):
    """Admin-managed SMS template. See DOMAIN_MODEL §5.9.

    Re-exported from ``operations.admin.message_template_mgmt.models`` so the
    admin panel can manage it without owning a duplicate table. The body
    column is ``body_fa`` to match the Persian-only naming convention used
    elsewhere in admin schemas.
    """

    __tablename__ = "message_templates"
    __table_args__ = (
        UniqueConstraint("ceremony_type_id", "trigger_code", name="uq_message_template_per_type"),
    )

    # NULL = generic fallback that applies to any ceremony type.
    ceremony_type_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("ceremony_types.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    trigger_code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    body_fa: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
