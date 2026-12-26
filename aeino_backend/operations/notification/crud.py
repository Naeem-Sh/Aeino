"""Database access layer for the notification module."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr

from .models import NOTIFICATION_CHANNEL_IN_APP, MessageTemplate, Notification

# ─────────────── MessageTemplate ───────────────


async def crud_get_template(db: AsyncSession, *, ceremony_type_id: int | None, trigger_code: str):
    """Return the specific (or generic) template for a trigger.

    Caller is expected to fall back to the generic (NULL ceremony_type_id) row
    if this returns None and a specific lookup was made.
    """
    where_clause = and_(
        MessageTemplate.trigger_code == trigger_code,
        MessageTemplate.is_active.is_(True),
        MessageTemplate.ceremony_type_id.is_(None)
        if ceremony_type_id is None
        else MessageTemplate.ceremony_type_id == ceremony_type_id,
    )
    stmt = (
        select(
            MessageTemplate.id,
            MessageTemplate.ceremony_type_id,
            MessageTemplate.trigger_code,
            MessageTemplate.body_fa.label("body"),
            MessageTemplate.is_active,
        )
        .where(where_clause)
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_list_templates_for_ceremony_type(db: AsyncSession, ceremony_type_id: int | None):
    """Return all active templates that apply to a ceremony type — both the
    type-specific ones and the generic fallbacks."""
    stmt = (
        select(
            MessageTemplate.id,
            MessageTemplate.ceremony_type_id,
            MessageTemplate.trigger_code,
            MessageTemplate.body_fa.label("body"),
            MessageTemplate.is_active,
        )
        .where(
            MessageTemplate.is_active.is_(True),
            (MessageTemplate.ceremony_type_id == ceremony_type_id)
            | (MessageTemplate.ceremony_type_id.is_(None)),
        )
        .order_by(MessageTemplate.ceremony_type_id.is_(None), MessageTemplate.trigger_code)
    )
    result = await db.execute(stmt)
    return result.mappings().all()


async def crud_insert_template(db: AsyncSession, data: dict[str, object]) -> int:
    """Plain insert — caller is responsible for the duplicate check.

    Translates the notification-module column name ``body`` into the admin
    module's storage column ``body_fa`` so callers don't need to know.
    """
    if "body" in data and "body_fa" not in data:
        data = {**data, "body_fa": data.pop("body")}
    obj = MessageTemplate(**data)
    db.add(obj)
    await db.flush()
    return obj.id


# ─────────────── Notification log ───────────────


async def crud_create_notification(db: AsyncSession, data: dict[str, object]) -> int:
    obj = Notification(**data)
    db.add(obj)
    await db.flush()
    return obj.id


async def crud_mark_notification_sent(
    db: AsyncSession, notification_id: int, provider_ref: str | None
) -> None:
    await db.execute(
        update(Notification)
        .where(Notification.id == notification_id)
        .values(
            status="sent",
            provider_ref=provider_ref,
            sent_at=datetime.now(UTC),
            attempts=Notification.attempts + 1,
        )
    )


async def crud_mark_notification_failed(
    db: AsyncSession,
    notification_id: int,
    error_message: str,
    *,
    current_attempts: int = 0,
    max_attempts: int = 3,
    backoff_base_seconds: int = 300,
) -> None:
    """Mark a notification as failed and schedule the next retry.

    Backoff is linear: next_retry_at = now + backoff_base_seconds * (new_attempts).
    When new_attempts >= max_attempts the status becomes dead_letter and no
    next_retry_at is set — the row is permanently abandoned.
    """
    from operations.notification.models import (
        NOTIFICATION_STATUS_DEAD_LETTER,
        NOTIFICATION_STATUS_FAILED,
    )

    new_attempts = current_attempts + 1
    if new_attempts >= max_attempts:
        status = NOTIFICATION_STATUS_DEAD_LETTER
        next_retry_at = None
    else:
        status = NOTIFICATION_STATUS_FAILED
        delay_seconds = backoff_base_seconds * new_attempts
        next_retry_at = datetime.now(UTC) + timedelta(seconds=delay_seconds)

    await db.execute(
        update(Notification)
        .where(Notification.id == notification_id)
        .values(
            status=status,
            error_message=error_message[:500],
            attempts=Notification.attempts + 1,
            next_retry_at=next_retry_at,
        )
    )


# ─────────────── Inbox (ADR 0038) ───────────────
#
# Every query here is filtered on `recipient_user_id == user_id` in SQL rather
# than on an id the caller passes alongside it. A message is the most personal
# row this system stores — it names a ceremony the reader was invited to and
# how much they gave — so ownership is a predicate on the statement itself, not
# a check a future refactor could forget to keep.


async def crud_list_inbox(db: AsyncSession, user_id: int, *, limit: int, offset: int):
    """One page of the user's messages, newest first.

    Ordered by `created_at` and then `id`: several notifications for one event
    (an invitation and its SMS twin, three receipts for one gift) are written
    inside a single transaction and can share a timestamp to the microsecond,
    and an unstable order would let a row appear on two pages and on neither.
    """
    stmt = (
        select(
            Notification.id,
            Notification.trigger_code,
            Notification.channel,
            Notification.body,
            Notification.ceremony_id,
            Notification.gift_id,
            Notification.read_at,
            Notification.created_at,
            ceremony_display_name_expr().label("ceremony_title"),
            Ceremony.short_code.label("ceremony_short_code"),
        )
        # Both joins are outer: a message about no ceremony still belongs in the
        # inbox, and `ceremony_display_name_expr` needs CeremonyType present in
        # the statement — an inner join on either would silently drop those rows.
        .outerjoin(Ceremony, Ceremony.id == Notification.ceremony_id)
        .outerjoin(CeremonyType, CeremonyType.id == Ceremony.ceremony_type_id)
        .where(Notification.recipient_user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_count_inbox(db: AsyncSession, user_id: int) -> int:
    stmt = select(func.count(Notification.id)).where(Notification.recipient_user_id == user_id)
    return int((await db.execute(stmt)).scalar_one())


async def crud_count_unread(db: AsyncSession, user_id: int) -> int:
    """How many in-app messages the user has not opened.

    Restricted to `in_app` deliberately — see the comment on `Notification.read_at`.
    """
    stmt = select(func.count(Notification.id)).where(
        Notification.recipient_user_id == user_id,
        Notification.channel == NOTIFICATION_CHANNEL_IN_APP,
        Notification.read_at.is_(None),
    )
    return int((await db.execute(stmt)).scalar_one())


async def crud_get_inbox_message(db: AsyncSession, notification_id: int, user_id: int):
    """One message, only if it is addressed to this user. None otherwise."""
    stmt = select(
        Notification.id,
        Notification.trigger_code,
        Notification.channel,
        Notification.recipient_phone,
        Notification.ceremony_id,
        Notification.read_at,
    ).where(Notification.id == notification_id, Notification.recipient_user_id == user_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_mark_read(
    db: AsyncSession, notification_id: int, user_id: int, now: datetime
) -> int:
    """Stamp one message as read. Returns 0 when it was already read.

    The `read_at IS NULL` predicate is what makes the first open distinguishable
    from every later one, so re-opening a message cannot re-fire the host-side
    read receipt or move its timestamp forward.
    """
    result = await db.execute(
        update(Notification)
        .where(
            Notification.id == notification_id,
            Notification.recipient_user_id == user_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=now)
    )
    return int(result.rowcount)


async def crud_mark_all_read(db: AsyncSession, user_id: int, now: datetime) -> int:
    """Stamp every unread in-app message of this user. Returns how many moved."""
    result = await db.execute(
        update(Notification)
        .where(
            Notification.recipient_user_id == user_id,
            Notification.channel == NOTIFICATION_CHANNEL_IN_APP,
            Notification.read_at.is_(None),
        )
        .values(read_at=now)
    )
    return int(result.rowcount)


async def crud_unread_in_app_messages(db: AsyncSession, user_id: int):
    """The user's unread in-app messages, read before a bulk mark-read.

    Needed because «خواندن همه» must fire the same per-message side effects one
    open would — a host watching their guest list has to see the same tick
    whether the guest tapped one message or cleared the whole inbox.
    """
    stmt = select(
        Notification.id,
        Notification.trigger_code,
        Notification.ceremony_id,
        Notification.recipient_phone,
    ).where(
        Notification.recipient_user_id == user_id,
        Notification.channel == NOTIFICATION_CHANNEL_IN_APP,
        Notification.read_at.is_(None),
    )
    return (await db.execute(stmt)).mappings().all()


# ─────────────── Ceremony lookup (for dispatch context) ───────────────


async def crud_get_ceremony_render_context(db: AsyncSession, ceremony_id: int):
    """Fetch the slice of Ceremony + CeremonyType needed for SMS rendering.

    Returns id, title, short_code, ceremony_type_id, ceremony_type_code,
    host_user_id, host_full_name, host_phone.
    """
    from operations.auth.models import User

    stmt = (
        select(
            Ceremony.id.label("ceremony_id"),
            ceremony_display_name_expr().label("ceremony_title"),
            Ceremony.short_code,
            Ceremony.host_user_id,
            Ceremony.ceremony_type_id,
            CeremonyType.code.label("ceremony_type_code"),
            User.full_name.label("host_full_name"),
            User.phone.label("host_phone"),
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .join(User, Ceremony.host_user_id == User.id)
        .where(Ceremony.id == ceremony_id)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_ceremony_owned_by(db: AsyncSession, ceremony_id: int, host_user_id: int) -> bool:
    stmt = (
        select(Ceremony.id)
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.first() is not None
