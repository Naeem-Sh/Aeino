"""Support ticket + message ORM models."""

from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base, IntPK, TimestampMixin


class SupportTicket(Base, IntPK, TimestampMixin):
    """One support conversation — either a ticket or a live-chat session."""

    __tablename__ = "support_tickets"

    # Identity — exactly one of these is set.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    guest_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    guest_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Opaque token given to the guest browser so it can poll/reply without a session cookie.
    guest_session_token: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )

    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    # "ticket" | "chat"
    channel: Mapped[str] = mapped_column(String(10), nullable=False, server_default="ticket")
    # "open" | "in_progress" | "resolved" | "closed"
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="open", index=True
    )

    messages: Mapped[list[SupportMessage]] = relationship(
        back_populates="ticket", lazy="noload", cascade="all, delete-orphan"
    )


class SupportMessage(Base, IntPK, TimestampMixin):
    """Single message within a SupportTicket thread."""

    __tablename__ = "support_messages"

    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # "user" (host/guest) | "agent" (admin staff)
    sender_type: Mapped[str] = mapped_column(String(10), nullable=False)
    sender_name: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_read_by_agent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    ticket: Mapped[SupportTicket] = relationship(back_populates="messages", lazy="raise")
