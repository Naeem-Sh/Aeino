"""Database access layer for the gift module."""

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from operations.auth.models import User
from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr

from .models import Gift
from .predicates import gift_is_gateway_backed, gift_is_gateway_paid


async def crud_create_gift(db: AsyncSession, data: dict[str, object]) -> int:
    obj = Gift(**data)
    db.add(obj)
    await db.flush()
    return obj.id


async def crud_get_gift_by_id(db: AsyncSession, gift_id: int):
    """Detail with payer info joined — used by service for owner checks
    and by host detail endpoint."""
    stmt = (
        select(
            Gift.id,
            Gift.ceremony_id,
            Gift.payer_user_id,
            User.full_name.label("payer_name"),
            User.phone.label("payer_phone"),
            Gift.honoree_name,
            Gift.honoree_phone,
            Gift.is_proxy_gift,
            Gift.amount,
            Gift.commission_amount,
            Gift.total_paid,
            Gift.status,
            Gift.payment_transaction_id,
            Gift.co_contributor_phones,
            Gift.paid_at,
            Gift.failed_at,
            Gift.refunded_at,
            Gift.failure_reason,
            Gift.created_at,
        )
        .join(User, Gift.payer_user_id == User.id)
        .where(Gift.id == gift_id)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_gift_by_payment_transaction(db: AsyncSession, payment_transaction_id: int):
    """Return the primary (oldest) gift attached to a payment_transaction.

    Multi-honoree initiate creates N gifts sharing one PT. This helper still
    returns one row for code paths that just need any gift's ceremony_id /
    primary identity. Callers that must touch ALL sibling gifts use
    :func:`crud_list_gifts_by_payment_transaction` instead.
    """
    stmt = (
        select(
            Gift.id,
            Gift.ceremony_id,
            Gift.payer_user_id,
            User.full_name.label("payer_name"),
            User.phone.label("payer_phone"),
            Gift.honoree_name,
            Gift.honoree_phone,
            Gift.is_proxy_gift,
            Gift.amount,
            Gift.commission_amount,
            Gift.total_paid,
            Gift.status,
            Gift.payment_transaction_id,
            Gift.paid_at,
            Gift.created_at,
        )
        .join(User, Gift.payer_user_id == User.id)
        .where(Gift.payment_transaction_id == payment_transaction_id)
        .order_by(Gift.id.asc())
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_list_gifts_by_payment_transaction(db: AsyncSession, payment_transaction_id: int):
    """Return every gift sharing the given payment_transaction_id.

    Used by the gateway-return handler to mark all sibling gifts paid (or
    failed) in lock-step. Order: id ascending so the first row is the
    "primary" one and downstream callers can dispatch a single notification
    against it if they want a per-payment digest.
    """
    stmt = (
        select(
            Gift.id,
            Gift.ceremony_id,
            Gift.payer_user_id,
            User.full_name.label("payer_name"),
            User.phone.label("payer_phone"),
            Gift.honoree_name,
            Gift.honoree_phone,
            Gift.is_proxy_gift,
            Gift.amount,
            Gift.commission_amount,
            Gift.total_paid,
            Gift.status,
            Gift.payment_transaction_id,
            Gift.paid_at,
            Gift.created_at,
        )
        .join(User, Gift.payer_user_id == User.id)
        .where(Gift.payment_transaction_id == payment_transaction_id)
        .order_by(Gift.id.asc())
    )
    result = await db.execute(stmt)
    return result.mappings().all()


async def crud_mark_gifts_paid_by_payment_transaction(
    db: AsyncSession, payment_transaction_id: int, paid_at: datetime | None = None
) -> list[int]:
    """Mark every still-pending gift attached to this PT as paid.

    Returns the list of gift_ids that transitioned. Idempotent: gifts that
    already moved past 'pending' are left untouched. The bulk UPDATE keeps
    all siblings consistent in a single statement.

    ``paid_at`` lets the caller pin the instant, so the gift-window stamp
    (ADR 0028) is computed from the exact timestamp written to the rows rather
    than a second `now()` a few milliseconds later.
    """
    stmt = (
        update(Gift)
        .where(Gift.payment_transaction_id == payment_transaction_id)
        .where(Gift.status == "pending")
        .values(status="paid", paid_at=paid_at or datetime.now(UTC))
        .returning(Gift.id)
    )
    result = await db.execute(stmt)
    return [int(row[0]) for row in result.all()]


async def crud_mark_gifts_failed_by_payment_transaction(
    db: AsyncSession, payment_transaction_id: int, reason: str | None
) -> list[int]:
    """Mark every still-pending gift attached to this PT as failed. Idempotent."""
    stmt = (
        update(Gift)
        .where(Gift.payment_transaction_id == payment_transaction_id)
        .where(Gift.status == "pending")
        .values(
            status="failed",
            failed_at=datetime.now(UTC),
            failure_reason=(reason or "")[:255] or None,
        )
        .returning(Gift.id)
    )
    result = await db.execute(stmt)
    return [int(row[0]) for row in result.all()]


async def crud_set_payment_transaction(
    db: AsyncSession, gift_id: int, payment_transaction_id: int
) -> None:
    await db.execute(
        update(Gift).where(Gift.id == gift_id).values(payment_transaction_id=payment_transaction_id)
    )


async def crud_list_gifts_for_host(
    db: AsyncSession,
    *,
    host_user_id: int,
    ceremony_id: int | None,
    status: str | None = None,
    limit: int = 200,
    offset: int = 0,
):
    """List gifts that belong to ceremonies owned by ``host_user_id``.

    If ``ceremony_id`` is given, scope to that one ceremony. Otherwise return
    all gifts across the host's ceremonies. Supports optional ``status``
    filter and basic limit/offset pagination.
    """
    from sqlalchemy import func

    base_where = [Ceremony.host_user_id == host_user_id]
    if ceremony_id is not None:
        base_where.append(Gift.ceremony_id == ceremony_id)
    if status is not None:
        base_where.append(Gift.status == status)

    items_stmt = (
        select(
            Gift.id,
            Gift.ceremony_id,
            User.full_name.label("payer_name"),
            Gift.honoree_name,
            Gift.is_proxy_gift,
            Gift.payment_transaction_id.is_(None).label("is_cash_gift"),
            Gift.amount,
            Gift.commission_amount,
            Gift.total_paid,
            Gift.status,
            Gift.paid_at,
            Gift.created_at,
        )
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .join(User, Gift.payer_user_id == User.id)
        .where(*base_where)
        .order_by(Gift.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    count_stmt = (
        select(func.count(Gift.id))
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .where(*base_where)
    )

    # Sum of amount for paid items only (ignore status filter for paid total)
    paid_where = [Ceremony.host_user_id == host_user_id, Gift.status == "paid"]
    if ceremony_id is not None:
        paid_where.append(Gift.ceremony_id == ceremony_id)

    paid_sum_stmt = (
        select(func.coalesce(func.sum(Gift.amount), 0))
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .where(*paid_where)
    )

    items_result = await db.execute(items_stmt)
    count_result = await db.execute(count_stmt)
    paid_sum_result = await db.execute(paid_sum_stmt)

    return (
        items_result.mappings().all(),
        int(count_result.scalar() or 0),
        int(paid_sum_result.scalar() or 0),
    )


async def crud_get_ceremony_for_gift_initiate(
    db: AsyncSession, short_code: str, *, for_update: bool = True
):
    """Resolve a short_code to ceremony fields needed during initiate.

    Includes ceremony_type code (string) for proxy-phone enforcement, the
    host's id (for safety checks), the host's suspension state (gifts are
    blocked while the host is suspended), the current status, and the
    gift-window deadline (ADR 0028).

    Takes a row lock on the ceremony (``FOR UPDATE OF ceremonies``) because the
    caller checks the window and then inserts gift rows. Without the lock the
    auto-close job could flip the ceremony to ``closed`` in the microseconds
    between the guard passing and the insert landing, and the gift would be
    written against a closed ceremony. ``of=Ceremony`` keeps the lock off the
    joined ``users`` / ``ceremony_types`` rows, which are only read for display.

    ``for_update=False`` is for read-only callers (the quote endpoint, which
    prices a gift without writing anything). Quotes are the second-heaviest
    guest call in the load profile; making them contend on the same row lock as
    real payments would serialise pricing behind the payment path for no gain.
    """
    stmt = (
        select(
            Ceremony.id,
            ceremony_display_name_expr().label("display_name"),
            Ceremony.host_user_id,
            Ceremony.status,
            Ceremony.closed_reason,
            Ceremony.gifts_close_at,
            Ceremony.ceremony_type_id,
            CeremonyType.code.label("ceremony_type_code"),
            User.suspended_at.label("host_suspended_at"),
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .join(User, Ceremony.host_user_id == User.id)
        .where(Ceremony.short_code == short_code.upper())
    )
    if for_update:
        stmt = stmt.with_for_update(of=Ceremony)
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_ceremony_gift_window(db: AsyncSession, ceremony_id: int):
    """Window + status fields of one ceremony, for the gateway-callback grace
    check (ADR 0028).

    Not row-locked: the callback path does not decide whether to *create* a
    gift, only whether to credit one that already exists, so it cannot race a
    close into an insert. Returns None on miss.
    """
    stmt = select(
        Ceremony.id,
        Ceremony.status,
        Ceremony.closed_reason,
        Ceremony.gifts_close_at,
    ).where(Ceremony.id == ceremony_id)
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_ceremony_code_and_type(
    db: AsyncSession, ceremony_id: int
) -> tuple[str, str] | None:
    """Return (short_code, ceremony_type_code) for building frontend redirect URLs."""
    from operations.ceremony.models import Ceremony as Cer
    from operations.ceremony.models import CeremonyType

    stmt = (
        select(
            Cer.short_code,
            CeremonyType.code.label("ceremony_type_code"),
        )
        .join(CeremonyType, Cer.ceremony_type_id == CeremonyType.id)
        .where(Cer.id == ceremony_id)
    )
    result = await db.execute(stmt)
    row = result.first()
    if row is None:
        return None
    return str(row[0]), str(row[1])


async def crud_get_user_full_name(db: AsyncSession, user_id: int) -> str | None:
    stmt = select(User.full_name).where(User.id == user_id)
    result = await db.execute(stmt)
    row = result.first()
    if row is None:
        return None
    return row[0] if row[0] else None


async def crud_get_user_phone(db: AsyncSession, user_id: int) -> str | None:
    stmt = select(User.phone).where(User.id == user_id)
    result = await db.execute(stmt)
    row = result.first()
    return row[0] if row else None


async def crud_get_user_for_gift_list(db: AsyncSession, user_id: int):
    """Fetch created_at + gift_history_consent in one round-trip.

    Replaces the three separate User queries previously issued at the top of
    svc_list_my_gifts (existence check + created_at + consent state).
    Returns a Row(created_at, gift_history_consent) or None when not found.
    """
    stmt = select(User.created_at, User.gift_history_consent).where(User.id == user_id)
    result = await db.execute(stmt)
    return result.first()


async def crud_link_gift_to_user_by_phone(db: AsyncSession, *, gift_id: int, user_id: int) -> None:
    """Attach an orphan gift (payer_user_id IS NULL) to the supplied user.

    Idempotent: only updates rows that still have payer_user_id NULL.
    """
    await db.execute(
        update(Gift)
        .where(Gift.id == gift_id)
        .where(Gift.payer_user_id.is_(None))
        .values(payer_user_id=user_id)
    )


async def crud_list_my_gifts(
    db: AsyncSession, *, user_id: int, page: int, page_size: int
) -> tuple[list, int]:
    """List paid + refunded gifts the user has sent, ordered newest first.

    Joined with ceremonies + host user for the display fields. The redaction
    decision happens in the service layer — this CRUD always returns the
    full set so the service has the data to count + decide per row.
    """
    base_filters = [
        Gift.payer_user_id == user_id,
        Gift.status.in_(["paid", "refunded"]),
        # A host's cash-gift records name the host as payer; they are not
        # gifts this user sent.
        gift_is_gateway_backed(),
    ]
    total = int((await db.execute(select(func.count(Gift.id)).where(*base_filters))).scalar_one())
    stmt = (
        select(
            Gift.id,
            Gift.ceremony_id,
            ceremony_display_name_expr().label("ceremony_title"),
            User.full_name.label("ceremony_host_name"),
            Gift.amount,
            Gift.commission_amount,
            Gift.total_paid,
            Gift.honoree_name,
            Gift.is_proxy_gift,
            Gift.status,
            Gift.paid_at,
            Gift.refunded_at,
            Gift.created_at,
        )
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .join(User, Ceremony.host_user_id == User.id)
        .where(*base_filters)
        .order_by(Gift.created_at.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    result = await db.execute(stmt)
    return list(result.mappings().all()), total


async def crud_get_gift_receipt(db: AsyncSession, *, gift_id: int):
    """Return receipt fields for one paid gift.

    Joins gift → payer user → ceremony → host user → ceremony_type.
    Only called after the service has confirmed payer ownership.
    """
    PayerUser = aliased(User, name="payer_user")
    HostUser = aliased(User, name="host_user")

    stmt = (
        select(
            Gift.id.label("gift_id"),
            ceremony_display_name_expr().label("ceremony_title"),
            CeremonyType.code.label("ceremony_type_code"),
            Ceremony.event_date,
            HostUser.full_name.label("host_name"),
            PayerUser.full_name.label("payer_name"),
            Gift.honoree_name,
            Gift.is_proxy_gift,
            Gift.amount,
            Gift.total_paid,
            Gift.paid_at,
        )
        .join(PayerUser, Gift.payer_user_id == PayerUser.id)
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .join(HostUser, Ceremony.host_user_id == HostUser.id)
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .where(Gift.id == gift_id)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_gift_group_header(db: AsyncSession, *, gift_id: int):
    """Resolve the payment-group header for one gift.

    Returns the ownership/state fields the summary service gates on
    (``payer_user_id``, ``status``, ``payment_transaction_id``) plus the
    ceremony facts the post-payment summary restates. Deliberately no money
    columns — those come from :func:`crud_list_gift_group_items`, which covers
    every sibling of the same payment rather than this one row.
    """
    HostUser = aliased(User, name="host_user")

    stmt = (
        select(
            Gift.id,
            Gift.payer_user_id,
            Gift.status,
            Gift.payment_transaction_id,
            Gift.ceremony_id,
            ceremony_display_name_expr().label("ceremony_title"),
            Ceremony.short_code.label("ceremony_short_code"),
            CeremonyType.code.label("ceremony_type_code"),
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
            HostUser.full_name.label("host_name"),
        )
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .join(HostUser, Ceremony.host_user_id == HostUser.id)
        .where(Gift.id == gift_id)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_list_gift_group_items(db: AsyncSession, *, payment_transaction_id: int):
    """List every gift that was paid for in one payment transaction.

    A multi-honoree initiate creates N sibling rows sharing one
    PaymentTransaction, and the post-payment summary lists all of them. Cash
    gifts carry no transaction and never reach here — the service rejects them
    first, since a NULL scope would collapse every cash gift into one group.
    """
    stmt = select(
        Gift.id,
        Gift.honoree_name,
        Gift.is_proxy_gift,
        Gift.amount,
        Gift.commission_amount,
        Gift.total_paid,
        Gift.status,
        Gift.paid_at,
    )
    stmt = stmt.where(Gift.payment_transaction_id == payment_transaction_id)
    result = await db.execute(stmt.order_by(Gift.id.asc()))
    return result.mappings().all()


async def crud_get_ceremony_for_cash_gift(db: AsyncSession, ceremony_id: int, host_user_id: int):
    """Verify the ceremony belongs to host_user_id; return status + window.

    Row-locked and window-bearing for the same reason as the initiate lookup:
    the caller guards on these values and then inserts a paid gift row.
    Returns None on miss.
    """
    stmt = (
        select(
            Ceremony.id,
            Ceremony.status,
            Ceremony.closed_reason,
            Ceremony.gifts_close_at,
        )
        .where(
            Ceremony.id == ceremony_id,
            Ceremony.host_user_id == host_user_id,
        )
        .with_for_update(of=Ceremony)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_count_pre_registration_paid_gifts(db: AsyncSession, *, user_id: int) -> int:
    """Count paid gifts the user sent before their account was created.

    Used by the welcome modal to decide whether to prompt at all.
    """
    from sqlalchemy import func

    user_created_stmt = select(User.created_at).where(User.id == user_id)
    cutoff = (await db.execute(user_created_stmt)).scalar_one_or_none()
    if cutoff is None:
        return 0
    stmt = (
        select(func.count(Gift.id))
        .where(Gift.payer_user_id == user_id)
        .where(gift_is_gateway_paid())
        .where(Gift.created_at < cutoff)
    )
    return int((await db.execute(stmt)).scalar_one() or 0)


async def crud_count_paid_direct_self_gifts(
    db: AsyncSession, *, payer_user_id: int, ceremony_id: int
) -> int:
    """Count the payer's own PAID, non-proxy gifts on one ceremony.

    Drives the second-self-gift confirmation guard in ``svc_initiate_gift``.
    Only gateway-paid rows count — an abandoned pending gift is not a contribution
    the payer would remember making, and a host's own cash-gift records are not
    payments at all — and only ``is_proxy_gift = False`` rows,
    because giving for several other people on one ceremony is expected.
    """
    stmt = (
        select(func.count(Gift.id))
        .where(Gift.payer_user_id == payer_user_id)
        .where(Gift.ceremony_id == ceremony_id)
        .where(Gift.is_proxy_gift.is_(False))
        .where(gift_is_gateway_paid())
    )
    return int((await db.execute(stmt)).scalar_one() or 0)
