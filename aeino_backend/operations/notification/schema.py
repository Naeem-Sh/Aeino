"""Pydantic schemas for the notification module.

Message bodies are authored exclusively by admins (MessageTemplate, managed
through the admin panel). The host surface is read-only — it can render a
lifecycle message and register a push token, nothing more.

The Notification log itself has no public schema yet — admin views it in v2.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# ─────────────── MessageTemplate (read-only for host) ───────────────


class MessageTemplateOut(BaseModel):
    id: int
    ceremony_type_id: int | None
    trigger_code: str
    body: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


# ─────────────── Lifecycle message rendering (registration / published / invite) ───────────────


class RenderedMessageOut(BaseModel):
    """Rendered body of an admin-editable lifecycle message (banner / modal / prompt).

    Returned by ``GET /api/notifications/rendered-message`` so the wizard
    and ceremony-detail pages can display copy the operator can edit
    without redeploying.
    """

    model_config = ConfigDict(from_attributes=True)

    trigger_code: str
    ceremony_id: int | None = None
    body: str


# ─────────────── Mobile push token registration ───────────────


class PushTokenIn(BaseModel):
    token: str = Field(..., min_length=10, max_length=300)

    model_config = ConfigDict(extra="ignore")


# ─────────────── Inbox — «دعوت‌نامه‌ها و پیام‌ها» (ADR 0038) ───────────────


class InboxMessageOut(BaseModel):
    """One message as the user's inbox renders it.

    `body` is the same admin-authored text the SMS carried — the inbox is a
    second *delivery* of a message, never a second authoring of one, so nothing
    here is host- or guest-supplied.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    # What kind of message this is. The client maps it to a Persian heading;
    # an unmapped code falls back to a generic one rather than rendering raw.
    trigger_code: str
    # sms | in_app — only `in_app` can be unread, so the client uses this to
    # decide whether a row is tappable-to-read or history.
    channel: str
    body: str
    read_at: datetime | None = None
    created_at: datetime

    # Context for the "open the ceremony" action. Both are None for a message
    # that is not about a ceremony, and `ceremony_short_code` is the only one of
    # the two that can address the public page.
    ceremony_id: int | None = None
    ceremony_title: str | None = None
    ceremony_short_code: str | None = None
    gift_id: int | None = None


class InboxListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[InboxMessageOut]
    total: int
    unread: int
    page: int
    page_size: int


class InboxUnreadOut(BaseModel):
    """Just the badge number — polled far more often than the list itself."""

    model_config = ConfigDict(from_attributes=True)

    unread: int


class InboxMarkReadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # How many rows this call actually moved from unread to read. 0 is a normal
    # answer, not an error: re-opening an already-read message is idempotent.
    marked: int
    unread: int


# ─────────────── Notification log (admin read, out of scope) ───────────────


class NotificationLogItem(BaseModel):
    id: int
    recipient_phone: str
    trigger_code: str
    status: str
    body: str
    sent_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
