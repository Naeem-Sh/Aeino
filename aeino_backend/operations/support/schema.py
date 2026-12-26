"""Pydantic schemas for the support module."""

from datetime import datetime

from pydantic import BaseModel, Field

# ─── inbound ──────────────────────────────────────────────────────────────────


class CreateTicketBody(BaseModel):
    subject: str = Field(min_length=2, max_length=200)
    first_message: str = Field(min_length=2, max_length=2000)
    channel: str = Field(pattern="^(ticket|chat)$")
    # Only required when the caller is not authenticated.
    guest_name: str | None = Field(None, min_length=2, max_length=100)
    guest_phone: str | None = Field(None, min_length=10, max_length=20)


class SendMessageBody(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    # Guest callers supply their session token in the body (vs. cookie for users).
    session_token: str | None = None


class UpdateTicketStatusBody(BaseModel):
    status: str = Field(pattern="^(open|in_progress|resolved|closed)$")


# ─── outbound ─────────────────────────────────────────────────────────────────


class CreateTicketOut(BaseModel):
    ticket_id: int
    session_token: str | None = None  # only for guest callers
    status: str
    channel: str


class MessageOut(BaseModel):
    id: int
    sender_type: str
    sender_name: str
    content: str
    created_at: datetime


class TicketMessagesOut(BaseModel):
    ticket_id: int
    subject: str
    status: str
    channel: str
    messages: list[MessageOut]


class TicketSummaryOut(BaseModel):
    id: int
    subject: str
    channel: str
    status: str
    created_at: datetime
    guest_name: str | None = None
    guest_phone: str | None = None
    user_id: int | None = None
    unread_count: int = 0


class TicketListOut(BaseModel):
    tickets: list[TicketSummaryOut]
    total: int


class TicketStatusOut(BaseModel):
    ticket_id: int
    status: str
