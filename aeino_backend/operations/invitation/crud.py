"""Database access layer for the invitation module.

All functions return mappings (per CLAUDE.md). No return type hints.
"""

from datetime import datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.payment.models import PaymentTransaction

from .constants import (
    ORDER_ACTIVE_STATUSES,
    ORDER_CREDIT_STATUSES,
    ORDER_OPEN_STATUSES,
    ORDER_PAID,
    ORDER_PENDING_PAYMENT,
    RECIPIENT_UNATTEMPTED_STATUSES,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_QUEUED,
    STATUS_SKIPPED,
)
from .models import InvitationOrder, InvitationRecipient


async def crud_get_owned_ceremony(db: AsyncSession, ceremony_id: int, host_user_id: int):
    """The ceremony row, only if this user hosts it. None otherwise.

    Ownership and existence collapse into one query on purpose — a host asking
    about someone else's ceremony gets the same 404 as one asking about a
    ceremony that does not exist, so the endpoint cannot be used to probe which
    ceremony IDs are real.

    The name comes from ``ceremony_display_name_expr`` rather than a column —
    ceremonies have no stored title (see `ceremony/naming.py`), and the invite
    page must show the same name the host sees everywhere else.

    ``setup_payment_status`` is carried out of the same query so the caller can
    enforce ADR 0035 §8 (the whole module is gated on a *verified* setup fee)
    without a second round trip. The join is an outer one on purpose: a ceremony
    that never reached the gateway has no transaction row, and that case has to
    reach the service as "unpaid", not as "not found".
    """
    stmt = (
        select(
            Ceremony.id,
            ceremony_display_name_expr().label("display_name"),
            Ceremony.status,
            Ceremony.host_user_id,
            Ceremony.ceremony_type_id,
            CeremonyType.code.label("ceremony_type_code"),
            PaymentTransaction.status.label("setup_payment_status"),
        )
        .join(CeremonyType, CeremonyType.id == Ceremony.ceremony_type_id)
        .outerjoin(
            PaymentTransaction,
            PaymentTransaction.id == Ceremony.setup_payment_transaction_id,
        )
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_list_recipients(db: AsyncSession, ceremony_id: int):
    stmt = (
        select(
            InvitationRecipient.id,
            InvitationRecipient.full_name,
            InvitationRecipient.phone,
            InvitationRecipient.source,
            InvitationRecipient.status,
            InvitationRecipient.in_app_delivered_at,
            InvitationRecipient.in_app_read_at,
            InvitationRecipient.created_at,
        )
        .where(InvitationRecipient.ceremony_id == ceremony_id)
        .order_by(InvitationRecipient.created_at.desc(), InvitationRecipient.id.desc())
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_count_recipients(db: AsyncSession, ceremony_id: int) -> int:
    stmt = select(func.count(InvitationRecipient.id)).where(
        InvitationRecipient.ceremony_id == ceremony_id
    )
    return int((await db.execute(stmt)).scalar_one())


async def crud_existing_phones(db: AsyncSession, ceremony_id: int) -> set[str]:
    """Every phone already on this ceremony's list, for pre-insert dedupe."""
    stmt = select(InvitationRecipient.phone).where(InvitationRecipient.ceremony_id == ceremony_id)
    return {str(row[0]) for row in (await db.execute(stmt)).all()}


async def crud_insert_recipients(db: AsyncSession, rows: list[dict[str, object]]) -> list[int]:
    """Insert a pre-deduplicated batch and return the new IDs in input order."""
    objs = [InvitationRecipient(**row) for row in rows]
    db.add_all(objs)
    await db.flush()
    return [obj.id for obj in objs]


async def crud_get_recipients_by_ids(db: AsyncSession, ids: list[int]):
    """Read back a freshly inserted batch, oldest-first.

    Used instead of synthesising the response from the input dicts, so the
    `created_at` the client caches is the one the database actually stamped.
    """
    stmt = (
        select(
            InvitationRecipient.id,
            InvitationRecipient.full_name,
            InvitationRecipient.phone,
            InvitationRecipient.source,
            InvitationRecipient.status,
            InvitationRecipient.in_app_delivered_at,
            InvitationRecipient.in_app_read_at,
            InvitationRecipient.created_at,
        )
        .where(InvitationRecipient.id.in_(ids))
        .order_by(InvitationRecipient.id)
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_mark_in_app_delivered(
    db: AsyncSession, recipient_id: int, *, user_id: int, now: datetime
) -> int:
    """Record that this guest's invitation reached their in-app inbox.

    The ``in_app_delivered_at IS NULL`` predicate is what keeps an SMS retry
    from writing a second copy: retries re-enter the same dispatch path, and
    the in-app message is delivered once per guest, not once per attempt.
    """
    result = await db.execute(
        update(InvitationRecipient)
        .where(InvitationRecipient.id == recipient_id)
        .where(InvitationRecipient.in_app_delivered_at.is_(None))
        .values(recipient_user_id=user_id, in_app_delivered_at=now)
    )
    return int(result.rowcount)


async def crud_mark_in_app_opened(
    db: AsyncSession, *, ceremony_id: int, phone: str, now: datetime
) -> int:
    """Stamp the read mark the host's guest list shows.

    Keyed on ``(ceremony_id, phone)`` — the pair the table is already unique on
    — rather than on an id carried through the notification row. That unique
    constraint is precisely the statement "this phone is one guest of this
    ceremony", so there is nothing a foreign key would add here beyond a column
    to keep in step.

    First open wins: re-opening the message must not move the timestamp, or the
    host would watch a guest appear to read the same invitation repeatedly.
    """
    result = await db.execute(
        update(InvitationRecipient)
        .where(InvitationRecipient.ceremony_id == ceremony_id)
        .where(InvitationRecipient.phone == phone)
        .where(InvitationRecipient.in_app_read_at.is_(None))
        .values(in_app_read_at=now)
    )
    return int(result.rowcount)


async def crud_get_recipient(db: AsyncSession, recipient_id: int, host_user_id: int):
    """One recipient, joined through the ceremony so ownership is enforced in SQL."""
    stmt = (
        select(
            InvitationRecipient.id,
            InvitationRecipient.ceremony_id,
            InvitationRecipient.full_name,
            InvitationRecipient.phone,
            InvitationRecipient.source,
            InvitationRecipient.status,
            InvitationRecipient.in_app_delivered_at,
            InvitationRecipient.in_app_read_at,
            InvitationRecipient.created_at,
        )
        .join(Ceremony, Ceremony.id == InvitationRecipient.ceremony_id)
        .where(InvitationRecipient.id == recipient_id)
        .where(Ceremony.host_user_id == host_user_id)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_phone_taken(db: AsyncSession, ceremony_id: int, phone: str, exclude_id: int) -> bool:
    stmt = (
        select(InvitationRecipient.id)
        .where(InvitationRecipient.ceremony_id == ceremony_id)
        .where(InvitationRecipient.phone == phone)
        .where(InvitationRecipient.id != exclude_id)
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def crud_update_recipient(
    db: AsyncSession, recipient_id: int, values: dict[str, object]
) -> None:
    stmt = (
        update(InvitationRecipient).where(InvitationRecipient.id == recipient_id).values(**values)
    )
    await db.execute(stmt)


async def crud_delete_recipient(db: AsyncSession, recipient_id: int) -> int:
    stmt = delete(InvitationRecipient).where(InvitationRecipient.id == recipient_id)
    return int((await db.execute(stmt)).rowcount)


async def crud_delete_all_recipients(db: AsyncSession, ceremony_id: int) -> int:
    """Empty the list of everyone who has not been sent to yet.

    Deliberately not every row. A guest who received their invitation is a
    delivery record the host paid for; wiping them would leave the ceremony with
    messages sent to people the list no longer names, which is unanswerable when
    a guest later asks why they were invited.
    """
    stmt = (
        delete(InvitationRecipient)
        .where(InvitationRecipient.ceremony_id == ceremony_id)
        .where(InvitationRecipient.status.in_(RECIPIENT_UNATTEMPTED_STATUSES))
    )
    return int((await db.execute(stmt)).rowcount)


# ═════════════════════════ orders + dispatch (ADR 0035) ═════════════════════


async def crud_pending_recipients(db: AsyncSession, ceremony_id: int):
    """Guests a new order may still pick up, oldest first.

    ``queued`` belongs to an order already paid for, and ``sent`` / ``failed``
    have had their attempt — re-inviting one of those means deleting and
    re-adding them. ``skipped`` is the exception and is included: credit ran out
    before its turn came, so it never got an attempt and is still waiting.
    """
    stmt = (
        select(InvitationRecipient.id, InvitationRecipient.full_name)
        .where(InvitationRecipient.ceremony_id == ceremony_id)
        .where(InvitationRecipient.status.in_(RECIPIENT_UNATTEMPTED_STATUSES))
        .order_by(InvitationRecipient.id)
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_credit_balance(db: AsyncSession, ceremony_id: int) -> int:
    """Unused capacity across every paid order of this ceremony.

    Scoped to the ceremony on purpose (ADR 0035 §4): the host bought messages
    for *this* ceremony, so leftovers follow it and nothing else.
    """
    stmt = select(
        func.coalesce(func.sum(InvitationOrder.credits_granted - InvitationOrder.credits_used), 0)
    ).where(
        InvitationOrder.ceremony_id == ceremony_id,
        InvitationOrder.status.in_(ORDER_CREDIT_STATUSES),
    )
    return int((await db.execute(stmt)).scalar_one())


async def crud_consume_credit(db: AsyncSession, ceremony_id: int) -> bool:
    """Burn exactly one credit off the oldest order that still has some.

    A single atomic ``UPDATE … WHERE id = (SELECT … LIMIT 1)``. Read-then-write
    would lose a decrement whenever two rows of the same batch are dispatched
    close together, and a lost decrement means a message sent for free.

    FIFO so that the package a host bought first is the one that empties first —
    which is also the order their receipt lists.
    """
    oldest = (
        select(InvitationOrder.id)
        .where(
            InvitationOrder.ceremony_id == ceremony_id,
            InvitationOrder.status.in_(ORDER_CREDIT_STATUSES),
            InvitationOrder.credits_used < InvitationOrder.credits_granted,
        )
        .order_by(InvitationOrder.id)
        .limit(1)
        .scalar_subquery()
    )
    result = await db.execute(
        update(InvitationOrder)
        .where(InvitationOrder.id == oldest)
        .values(credits_used=InvitationOrder.credits_used + 1)
    )
    return int(result.rowcount) > 0


async def crud_create_order(db: AsyncSession, values: dict[str, object]) -> int:
    obj = InvitationOrder(**values)
    db.add(obj)
    await db.flush()
    return obj.id


async def crud_get_order(db: AsyncSession, order_id: int):
    stmt = select(InvitationOrder).where(InvitationOrder.id == order_id)
    return (await db.execute(stmt)).scalars().first()


async def crud_get_order_by_transaction(db: AsyncSession, payment_transaction_id: int):
    stmt = select(
        InvitationOrder.id,
        InvitationOrder.ceremony_id,
        InvitationOrder.status,
        InvitationOrder.credits_granted,
        InvitationOrder.base_fee_rial,
        InvitationOrder.packages_fee_rial,
        InvitationOrder.total_fee_rial,
    ).where(InvitationOrder.payment_transaction_id == payment_transaction_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_list_orders(db: AsyncSession, ceremony_id: int):
    stmt = (
        select(
            InvitationOrder.id,
            InvitationOrder.status,
            InvitationOrder.rendered_body,
            InvitationOrder.credits_granted,
            InvitationOrder.credits_used,
            InvitationOrder.attempts_max,
            InvitationOrder.recipient_count_at_purchase,
            InvitationOrder.base_fee_rial,
            InvitationOrder.packages_fee_rial,
            InvitationOrder.total_fee_rial,
            InvitationOrder.packages_json,
            InvitationOrder.created_at,
            InvitationOrder.paid_at,
            InvitationOrder.dispatch_finished_at,
        )
        .where(InvitationOrder.ceremony_id == ceremony_id)
        .order_by(InvitationOrder.id.desc())
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_open_order(db: AsyncSession, ceremony_id: int):
    """The order blocking a new one: unpaid, or paid but still sending.

    Two orders in flight at once would double-queue the same recipients and
    make the coverage estimate meaningless, so the service refuses to create a
    second while one is open.
    """
    stmt = (
        select(InvitationOrder.id, InvitationOrder.status, InvitationOrder.created_at)
        .where(InvitationOrder.ceremony_id == ceremony_id)
        .where(InvitationOrder.status.in_(ORDER_OPEN_STATUSES))
        .order_by(InvitationOrder.id.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_update_order(db: AsyncSession, order_id: int, values: dict[str, object]) -> int:
    result = await db.execute(
        update(InvitationOrder).where(InvitationOrder.id == order_id).values(**values)
    )
    return int(result.rowcount)


async def crud_mark_order_paid(db: AsyncSession, order_id: int, paid_at: datetime) -> int:
    """pending_payment → paid, once. Returns 0 on a duplicate callback.

    The status predicate is what makes a replayed gateway callback harmless:
    the second one matches no row, so the dispatch job cannot be started twice
    for the same payment.
    """
    result = await db.execute(
        update(InvitationOrder)
        .where(InvitationOrder.id == order_id)
        .where(InvitationOrder.status == ORDER_PENDING_PAYMENT)
        .values(status=ORDER_PAID, paid_at=paid_at)
    )
    return int(result.rowcount)


async def crud_attach_recipients(db: AsyncSession, order_id: int, recipient_ids: list[int]) -> int:
    """Move a set of not-yet-attempted guests into this order's queue.

    The status filter is not redundant with the caller's id list: it is what
    stops a row that was sent between the quote and the payment from being
    queued a second time and charged twice.
    """
    result = await db.execute(
        update(InvitationRecipient)
        .where(InvitationRecipient.id.in_(recipient_ids))
        .where(InvitationRecipient.status.in_(RECIPIENT_UNATTEMPTED_STATUSES))
        .values(order_id=order_id, status=STATUS_QUEUED, attempt_count=0, next_attempt_at=None)
    )
    return int(result.rowcount)


async def crud_release_recipients(db: AsyncSession, order_id: int) -> int:
    """Hand an expired order's guests back, so the next order can take them."""
    result = await db.execute(
        update(InvitationRecipient)
        .where(InvitationRecipient.order_id == order_id)
        .where(InvitationRecipient.status == STATUS_QUEUED)
        .values(order_id=None, status=STATUS_PENDING, next_attempt_at=None)
    )
    return int(result.rowcount)


async def crud_due_recipients(db: AsyncSession, order_id: int, now: datetime, limit: int):
    """Rows this order still owes a send, due now.

    A `failed` row is retryable while it has attempts left; the attempt ceiling
    is compared against the order's own `attempts_max`, because that number is
    what the host paid for rather than a global setting.
    """
    stmt = (
        select(
            InvitationRecipient.id,
            InvitationRecipient.full_name,
            InvitationRecipient.phone,
            InvitationRecipient.attempt_count,
            InvitationRecipient.in_app_delivered_at,
        )
        .join(InvitationOrder, InvitationOrder.id == InvitationRecipient.order_id)
        .where(InvitationRecipient.order_id == order_id)
        .where(InvitationRecipient.status.in_((STATUS_QUEUED, STATUS_FAILED)))
        .where(InvitationRecipient.attempt_count < InvitationOrder.attempts_max)
        .where(
            or_(
                InvitationRecipient.next_attempt_at.is_(None),
                InvitationRecipient.next_attempt_at <= now,
            )
        )
        .order_by(InvitationRecipient.next_attempt_at.nulls_first(), InvitationRecipient.id)
        .limit(limit)
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_count_outstanding(db: AsyncSession, order_id: int) -> int:
    """How many of this order's rows could still be sent to."""
    stmt = (
        select(func.count(InvitationRecipient.id))
        .select_from(InvitationRecipient)
        .join(InvitationOrder, InvitationOrder.id == InvitationRecipient.order_id)
        .where(InvitationRecipient.order_id == order_id)
        .where(InvitationRecipient.status.in_((STATUS_QUEUED, STATUS_FAILED)))
        .where(InvitationRecipient.attempt_count < InvitationOrder.attempts_max)
    )
    return int((await db.execute(stmt)).scalar_one())


async def crud_skip_remaining(db: AsyncSession, order_id: int) -> int:
    """Mark everything still waiting as `skipped` — credit ran out.

    Distinct from `failed`: no attempt was made for these, so support can tell
    an under-bought order apart from an operator rejecting a number.
    """
    result = await db.execute(
        update(InvitationRecipient)
        .where(InvitationRecipient.order_id == order_id)
        .where(InvitationRecipient.status.in_((STATUS_QUEUED, STATUS_FAILED)))
        .values(status=STATUS_SKIPPED, next_attempt_at=None)
    )
    return int(result.rowcount)


async def crud_record_attempt(
    db: AsyncSession, recipient_id: int, values: dict[str, object]
) -> None:
    await db.execute(
        update(InvitationRecipient)
        .where(InvitationRecipient.id == recipient_id)
        .values(attempt_count=InvitationRecipient.attempt_count + 1, **values)
    )


async def crud_active_orders(db: AsyncSession, limit: int):
    """Paid orders the dispatch job still has work for."""
    stmt = (
        select(
            InvitationOrder.id,
            InvitationOrder.ceremony_id,
            InvitationOrder.status,
            InvitationOrder.rendered_body,
            InvitationOrder.attempts_max,
        )
        .where(InvitationOrder.status.in_(ORDER_ACTIVE_STATUSES))
        .order_by(InvitationOrder.id)
        .limit(limit)
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_stale_unpaid_orders(db: AsyncSession, cutoff: datetime, limit: int):
    stmt = (
        select(InvitationOrder.id)
        .where(InvitationOrder.status == ORDER_PENDING_PAYMENT)
        .where(InvitationOrder.created_at < cutoff)
        .order_by(InvitationOrder.id)
        .limit(limit)
    )
    return [int(row[0]) for row in (await db.execute(stmt)).all()]


async def crud_recipient_status_counts(db: AsyncSession, ceremony_id: int) -> dict[str, int]:
    """{status: count} for one ceremony's guest list."""
    stmt = (
        select(InvitationRecipient.status, func.count(InvitationRecipient.id))
        .where(InvitationRecipient.ceremony_id == ceremony_id)
        .group_by(InvitationRecipient.status)
    )
    return {str(status): int(count) for status, count in (await db.execute(stmt)).all()}
