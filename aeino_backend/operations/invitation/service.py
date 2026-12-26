"""Business logic for the invitation module.

The whole module has one interesting decision in it: a bulk add never fails as
a unit. A host who imports a 300-row spreadsheet with four bad phone numbers
wants the 296 good rows saved and the four handed back — not a 422 and an
untouched list. So every row is judged on its own and comes back in either
``added`` or ``rejected`` with a reason the UI can render next to the row.

The only 4xx responses are for things that are true of the *request* rather
than of a row: the ceremony is not yours, is not published, or the batch is
larger than one request is allowed to carry.
"""

import hashlib
import re
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.utils import normalize_phone
from operations.ceremony.models import CEREMONY_STATUS_PUBLISHED
from operations.payment.models import PAYMENT_STATUS_VERIFIED

from .constants import (
    DEFAULT_IMPORT_MAX_ROWS,
    DEFAULT_MAX_BODY_LENGTH,
    DEFAULT_MAX_RECIPIENTS,
    NAME_MAX_LEN,
    ORDER_EXPIRED,
    ORDER_PAID,
    ORDER_PENDING_PAYMENT,
    RECIPIENT_UNATTEMPTED_STATUSES,
    REJECT_ALREADY_ADDED,
    REJECT_DUPLICATE_IN_BATCH,
    REJECT_INVALID_NAME,
    REJECT_INVALID_PHONE,
    REJECT_LIMIT_REACHED,
    SAMPLE_GUEST_NAME,
    SETTING_IMPORT_MAX_ROWS,
    SETTING_MAX_BODY_LENGTH,
    SETTING_MAX_RECIPIENTS,
    STATUS_PENDING,
)
from .crud import (
    crud_attach_recipients,
    crud_count_recipients,
    crud_create_order,
    crud_delete_all_recipients,
    crud_delete_recipient,
    crud_existing_phones,
    crud_get_order_by_transaction,
    crud_get_owned_ceremony,
    crud_get_recipient,
    crud_get_recipients_by_ids,
    crud_insert_recipients,
    crud_list_orders,
    crud_list_recipients,
    crud_mark_in_app_opened,
    crud_mark_order_paid,
    crud_open_order,
    crud_pending_recipients,
    crud_phone_taken,
    crud_recipient_status_counts,
    crud_release_recipients,
    crud_update_order,
    crud_update_recipient,
)
from .pricing import compute_total_fee, read_pricing
from .schema import (
    OrderCreateIn,
    OrderCreateOut,
    OrderListOut,
    OrderOut,
    OrderPreviewOut,
    RecipientBulkIn,
    RecipientBulkOut,
    RecipientDeleteOut,
    RecipientListOut,
    RecipientOut,
    RecipientUpdateIn,
    RejectedRecipient,
    RejectReason,
)

# The literal that stands in for the guest name inside a stored order body.
# Kept as the raw placeholder token rather than a sentinel string so the stored
# snapshot is still a readable template — and so substituting it at dispatch is
# a plain `.replace`, with no second render pass that could pick up an edited
# admin template.
_GUEST_NAME_TOKEN = "{guest_name}"  # noqa: S105 — a template token, not a secret

# Iranian mobile in E.164 — the only shape an SMS invitation can reach.
_E164_IR_MOBILE = re.compile(r"^\+989\d{9}$")

# Control characters and bidi overrides. A name lands in an SMS body and in the
# host's own list; an embedded RLO can make a number read backwards on screen.
_UNSAFE_NAME_CHARS = re.compile(r"[\x00-\x1f\x7f‎‏‪-‮⁦-⁩]")


async def _read_setting(db: AsyncSession, key: str) -> Any:
    """Raw system_setting value, or None when it is missing or unreadable."""
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        return None if row is None else row["value"]
    except Exception:  # admin module absent in some test paths
        return None


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    """Integer system_setting with a safe fallback.

    Same shape as `operations.ceremony.gift_window._read_int_setting` — kept
    local for the same reason: no runtime import of the admin module on a path
    that must work on a database seeded only with this module's tables.
    """
    val = await _read_setting(db, key)
    if val is None:
        return default
    try:
        return int(val) if isinstance(val, int) else int(str(val))
    except (TypeError, ValueError):
        return default


async def _read_limits(db: AsyncSession) -> tuple[int, int]:
    """(max recipients per ceremony, max rows per import request).

    A non-positive configured value would mean "no guest may ever be added",
    which is never what an operator means by typing 0 — treat it as the shipped
    default rather than as a silent outage of the feature.
    """
    max_recipients = await _read_int_setting(db, SETTING_MAX_RECIPIENTS, DEFAULT_MAX_RECIPIENTS)
    import_max_rows = await _read_int_setting(db, SETTING_IMPORT_MAX_ROWS, DEFAULT_IMPORT_MAX_ROWS)
    return (
        max_recipients if max_recipients > 0 else DEFAULT_MAX_RECIPIENTS,
        import_max_rows if import_max_rows > 0 else DEFAULT_IMPORT_MAX_ROWS,
    )


def _clean_name(raw: str) -> str:
    """Collapse whitespace, drop control/bidi characters, clamp to the column."""
    stripped = _UNSAFE_NAME_CHARS.sub("", raw)
    return re.sub(r"\s+", " ", stripped).strip()[:NAME_MAX_LEN]


async def _require_owned_ceremony(
    db: AsyncSession, ceremony_id: int, user_id: int
) -> dict[str, Any]:
    """The caller's ceremony, with the setup fee proven paid.

    ADR 0035 §8: the whole invitation feature — reading the list included — is
    gated on a *verified* setup-fee transaction, not on the ceremony's status.
    Status would work today, since nothing publishes without paying, but it is
    a consequence rather than the condition: any future path that publishes a
    ceremony some other way would quietly open this door too.
    """
    row = await crud_get_owned_ceremony(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    if str(row["setup_payment_status"] or "") != PAYMENT_STATUS_VERIFIED:
        raise app_error(402, ErrorCode.INVITATION_SETUP_FEE_UNPAID)
    return dict(row)


def _require_published(ceremony: dict[str, Any]) -> None:
    """Guest lists are only editable while the ceremony can still take gifts.

    Enforced on writes only: a host whose ceremony has closed keeps read access
    to the list they built (and can still clear it), because the alternative is
    data they can see referenced in the UI but never inspect.
    """
    if str(ceremony["status"]) != CEREMONY_STATUS_PUBLISHED:
        raise app_error(409, ErrorCode.INVITATION_CEREMONY_NOT_ELIGIBLE)


def _to_out(row: Any) -> RecipientOut:
    return RecipientOut(
        id=int(row["id"]),
        full_name=str(row["full_name"]),
        phone=str(row["phone"]),
        source=row["source"],
        status=row["status"],
        in_app_delivered_at=row["in_app_delivered_at"],
        in_app_read_at=row["in_app_read_at"],
        created_at=row["created_at"],
    )


async def svc_list_recipients(db: AsyncSession, ceremony_id: int, user_id: int) -> RecipientListOut:
    ceremony = await _require_owned_ceremony(db, ceremony_id, user_id)
    max_recipients, import_max_rows = await _read_limits(db)
    rows = await crud_list_recipients(db, ceremony_id)
    return RecipientListOut(
        ceremony_id=ceremony_id,
        ceremony_title=str(ceremony["display_name"] or ""),
        recipients=[_to_out(r) for r in rows],
        total=len(rows),
        max_recipients=max_recipients,
        remaining=max(0, max_recipients - len(rows)),
        import_max_rows=import_max_rows,
    )


async def svc_add_recipients(
    db: AsyncSession, ceremony_id: int, user_id: int, payload: RecipientBulkIn
) -> RecipientBulkOut:
    ceremony = await _require_owned_ceremony(db, ceremony_id, user_id)
    _require_published(ceremony)

    max_recipients, import_max_rows = await _read_limits(db)
    if len(payload.recipients) > import_max_rows:
        raise app_error(
            413,
            ErrorCode.INVITATION_BATCH_TOO_LARGE,
            max_rows=import_max_rows,
            received=len(payload.recipients),
        )

    existing_phones = await crud_existing_phones(db, ceremony_id)
    current_total = len(existing_phones)
    remaining = max(0, max_recipients - current_total)

    accepted: list[dict[str, object]] = []
    rejected: list[RejectedRecipient] = []
    seen_in_batch: set[str] = set()

    for item in payload.recipients:
        name = _clean_name(item.full_name)
        phone = normalize_phone(item.phone)
        reason: RejectReason

        if not name:
            reason = REJECT_INVALID_NAME
        elif not _E164_IR_MOBILE.match(phone):
            reason = REJECT_INVALID_PHONE
        elif phone in seen_in_batch:
            reason = REJECT_DUPLICATE_IN_BATCH
        elif phone in existing_phones:
            reason = REJECT_ALREADY_ADDED
        elif len(accepted) >= remaining:
            reason = REJECT_LIMIT_REACHED
        else:
            seen_in_batch.add(phone)
            accepted.append(
                {
                    "ceremony_id": ceremony_id,
                    "full_name": name,
                    # Store what normalization produced, not what was typed —
                    # this is the value the unique constraint compares.
                    "phone": phone,
                    "source": payload.source,
                    "status": STATUS_PENDING,
                }
            )
            continue

        rejected.append(
            RejectedRecipient(
                row=item.row,
                # Echo the host's own input back, uncleaned, so the row they
                # see in the error list is the row they wrote.
                full_name=item.full_name,
                phone=item.phone,
                reason=reason,
            )
        )

    added: list[RecipientOut] = []
    if accepted:
        new_ids = await crud_insert_recipients(db, accepted)
        await db.commit()
        added = [_to_out(r) for r in await crud_get_recipients_by_ids(db, new_ids)]

    total = current_total + len(added)
    return RecipientBulkOut(
        added=added,
        added_count=len(added),
        rejected=rejected,
        total=total,
        remaining=max(0, max_recipients - total),
    )


def _require_unattempted(row: Mapping[str, Any]) -> None:
    """Refuse to touch a guest whose invitation has already been acted on.

    Once a row is `queued`, `sent` or `failed` it is a delivery record, not a
    draft: the host paid for that attempt, and its outcome is what answers "did
    my guest get it". Editing the name would misattribute a message that has
    already gone out under the old one, changing the number would claim a
    delivery to a phone that never received it, and deleting it would erase a
    charge from the ledger the host is reading.

    `pending` and `skipped` stay editable — neither has cost anything yet.
    """
    if str(row["status"]) not in RECIPIENT_UNATTEMPTED_STATUSES:
        raise app_error(409, ErrorCode.INVITATION_RECIPIENT_LOCKED)


async def svc_update_recipient(
    db: AsyncSession, recipient_id: int, user_id: int, payload: RecipientUpdateIn
) -> RecipientOut:
    row = await crud_get_recipient(db, recipient_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.INVITATION_RECIPIENT_NOT_FOUND)
    _require_unattempted(row)
    ceremony = await _require_owned_ceremony(db, int(row["ceremony_id"]), user_id)
    _require_published(ceremony)

    name = _clean_name(payload.full_name)
    if not name:
        raise app_error(400, ErrorCode.INVITATION_INVALID_NAME)
    phone = normalize_phone(payload.phone)
    if not _E164_IR_MOBILE.match(phone):
        raise app_error(400, ErrorCode.INVITATION_INVALID_PHONE)
    if await crud_phone_taken(db, int(row["ceremony_id"]), phone, recipient_id):
        raise app_error(409, ErrorCode.INVITATION_RECIPIENT_DUPLICATE)

    await crud_update_recipient(db, recipient_id, {"full_name": name, "phone": phone})
    await db.commit()

    updated = await crud_get_recipient(db, recipient_id, user_id)
    if updated is None:  # pragma: no cover — deleted between update and read
        raise app_error(404, ErrorCode.INVITATION_RECIPIENT_NOT_FOUND)
    return _to_out(updated)


async def svc_delete_recipient(
    db: AsyncSession, recipient_id: int, user_id: int
) -> RecipientDeleteOut:
    row = await crud_get_recipient(db, recipient_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.INVITATION_RECIPIENT_NOT_FOUND)
    _require_unattempted(row)
    ceremony_id = int(row["ceremony_id"])

    deleted = await crud_delete_recipient(db, recipient_id)
    await db.commit()
    return await _delete_out(db, ceremony_id, deleted)


async def svc_clear_recipients(
    db: AsyncSession, ceremony_id: int, user_id: int
) -> RecipientDeleteOut:
    await _require_owned_ceremony(db, ceremony_id, user_id)
    deleted = await crud_delete_all_recipients(db, ceremony_id)
    await db.commit()
    return await _delete_out(db, ceremony_id, deleted)


async def _delete_out(db: AsyncSession, ceremony_id: int, deleted: int) -> RecipientDeleteOut:
    max_recipients, _ = await _read_limits(db)
    total = await crud_count_recipients(db, ceremony_id)
    return RecipientDeleteOut(
        deleted=deleted,
        total=total,
        remaining=max(0, max_recipients - total),
    )


# ═════════════════════ dispatch: orders + pricing (ADR 0035) ════════════════


def _longest_name(names: list[str]) -> str:
    """The longest guest name on this list, or the shipped sample if empty.

    The preview's whole job is to tell the host what the worst message will
    look like. Rendering a two-syllable sample when the list contains
    «محمدرضا حسینی‌نژاد» would understate the length by a third, which is
    exactly the case the length ceiling exists to catch.
    """
    best = ""
    for name in names:
        if len(name) > len(best):
            best = name
    return best or SAMPLE_GUEST_NAME


async def _render_for_host(
    db: AsyncSession, ceremony_id: int, guest_name: str
) -> tuple[str, int | None]:
    from operations.notification.service import svc_render_invitation_body

    return await svc_render_invitation_body(db, ceremony_id=ceremony_id, guest_name=guest_name)


async def svc_order_preview(db: AsyncSession, ceremony_id: int, user_id: int) -> OrderPreviewOut:
    """Everything the send screen needs: the text to approve and the price.

    The price is fully determined by the guest list — a flat per-recipient fee
    times the number of pending guests — so there is nothing for the host to
    choose and the preview already carries the exact total the order will
    charge. Computed server-side through the same ``compute_total_fee`` the
    order uses, so an admin formula override (if any) cannot make the two
    disagree.
    """
    ceremony = await _require_owned_ceremony(db, ceremony_id, user_id)
    _require_published(ceremony)

    pending = await crud_pending_recipients(db, ceremony_id)
    sample_name = _longest_name([str(r["full_name"]) for r in pending])
    body, _template_type_id = await _render_for_host(db, ceremony_id, sample_name)

    max_body_length = await _read_int_setting(db, SETTING_MAX_BODY_LENGTH, DEFAULT_MAX_BODY_LENGTH)
    if max_body_length <= 0:
        max_body_length = DEFAULT_MAX_BODY_LENGTH

    per_recipient_fee, _max_attempts = await read_pricing(db)
    total_recipients = await crud_count_recipients(db, ceremony_id)
    total_fee = compute_total_fee(per_recipient_fee, len(pending))

    return OrderPreviewOut(
        ceremony_id=ceremony_id,
        ceremony_title=str(ceremony["display_name"] or ""),
        message_preview=body,
        sample_guest_name=sample_name,
        body_length=len(body),
        max_body_length=max_body_length,
        body_over_limit=len(body) > max_body_length,
        pending_count=len(pending),
        total_recipients=total_recipients,
        per_recipient_fee_rial=per_recipient_fee,
        total_fee_rial=total_fee,
    )


async def svc_create_order(
    db: AsyncSession,
    ceremony_id: int,
    user_id: int,
    payload: OrderCreateIn,
    *,
    api_base: str,
    return_origin: str | None,
) -> OrderCreateOut:
    """Snapshot the approved message, price it, and send the host to the gateway.

    The order is written *before* the payment is initiated and left in
    ``pending_payment``. If the host never pays, the sweep in the dispatch job
    expires it and hands its recipients back — which is cheaper than trying to
    reason about a gateway session that may or may not still be alive.
    """
    ceremony = await _require_owned_ceremony(db, ceremony_id, user_id)
    _require_published(ceremony)

    if not payload.accept_message:
        raise app_error(400, ErrorCode.INVITATION_MESSAGE_NOT_ACCEPTED)

    open_order = await crud_open_order(db, ceremony_id)
    if open_order is not None:
        raise app_error(
            409,
            ErrorCode.INVITATION_ORDER_IN_PROGRESS,
            order_id=int(open_order["id"]),
            order_status=str(open_order["status"]),
        )

    pending = await crud_pending_recipients(db, ceremony_id)
    if not pending:
        raise app_error(409, ErrorCode.INVITATION_NO_RECIPIENTS)

    recipient_count = len(pending)
    per_recipient_fee, max_attempts = await read_pricing(db)
    total_fee = compute_total_fee(per_recipient_fee, recipient_count)
    # No formula pricing any more — the charge is the flat rule above.
    formula_version_id = None
    # Enough capacity for every pending guest to exhaust the retry cap — the
    # host pays per guest, the retries are included, and the dispatcher draws
    # from this pool one credit per attempt.
    credits_granted = recipient_count * max_attempts

    sample_name = _longest_name([str(r["full_name"]) for r in pending])
    body, template_type_id = await _render_for_host(db, ceremony_id, sample_name)
    if not body.strip():
        raise app_error(409, ErrorCode.INVITATION_TEMPLATE_MISSING)

    # Store the template with `{guest_name}` still in it: the host approved a
    # body whose only variable part is the name, and substituting per recipient
    # at dispatch is what makes that true (ADR 0035 §3).
    template_body, _ = await _render_for_host(db, ceremony_id, _GUEST_NAME_TOKEN)

    now = datetime.now(UTC)
    order_id = await crud_create_order(
        db,
        {
            "ceremony_id": ceremony_id,
            "status": ORDER_PENDING_PAYMENT,
            "rendered_body": template_body,
            "body_hash": hashlib.sha256(template_body.encode("utf-8")).hexdigest(),
            "template_ceremony_type_id": template_type_id,
            # No package selection any more; the receipt is the flat total.
            "packages_json": None,
            "credits_granted": credits_granted,
            "credits_used": 0,
            "attempts_max": max_attempts,
            "recipient_count_at_purchase": recipient_count,
            # There is no base fee; the whole charge is the per-recipient total.
            # Kept in `packages_fee_rial` so the invariant base + packages ==
            # total still holds for the accounting entry.
            "base_fee_rial": 0,
            "packages_fee_rial": total_fee,
            "total_fee_rial": total_fee,
            "formula_version_id": formula_version_id,
            "confirmed_at": now,
        },
    )
    await crud_attach_recipients(db, order_id, [int(r["id"]) for r in pending])

    # Nothing to charge — the operator set the per-recipient fee to zero.
    # Skipping the gateway is not an optimisation here: a zero-rial transaction
    # is rejected by every adapter we have.
    if total_fee <= 0:
        await crud_update_order(db, order_id, {"status": ORDER_PAID, "paid_at": now})
        await db.commit()
        return OrderCreateOut(
            order_id=order_id,
            total_fee_rial=0,
            recipient_count=recipient_count,
            payment_url=None,
            payment_transaction_id=None,
            status=ORDER_PAID,
        )

    from operations.payment.client import PaymentClient

    client = PaymentClient(api_base=api_base)
    init_result = await client.initiate_for_invitation(
        db,
        ceremony_id=ceremony_id,
        amount=total_fee,
        description=f"ارسال دعوت‌نامه — {str(ceremony['display_name'])[:100]}",
        callback_url=f"{api_base.rstrip('/')}/api/invitations/payment_return",
        idempotency_key=uuid.uuid4().hex,
        metadata={"ceremony_id": ceremony_id, "purpose": "invitation", "order_id": order_id},
        return_origin=return_origin,
        owner_user_id=user_id,
    )
    await crud_update_order(
        db, order_id, {"payment_transaction_id": init_result.payment_transaction_id}
    )
    await db.commit()

    return OrderCreateOut(
        order_id=order_id,
        total_fee_rial=total_fee,
        recipient_count=recipient_count,
        payment_url=init_result.payment_url,
        payment_transaction_id=init_result.payment_transaction_id,
        status=ORDER_PENDING_PAYMENT,
    )


async def svc_mark_order_paid(
    db: AsyncSession, payment_transaction_id: int
) -> tuple[int | None, int | None]:
    """Flip the order behind a verified transaction to ``paid``.

    Returns ``(ceremony_id, order_id)`` so the caller can build the redirect.
    Idempotent through the status predicate in ``crud_mark_order_paid``: a
    replayed callback updates nothing and the dispatch job is not re-armed.
    """
    order = await crud_get_order_by_transaction(db, payment_transaction_id)
    if order is None:
        return None, None
    order_id = int(order["id"])
    ceremony_id = int(order["ceremony_id"])
    transitioned = await crud_mark_order_paid(db, order_id, datetime.now(UTC))
    if transitioned:
        await _post_order_journal_entry(db, order)
    await db.commit()
    return ceremony_id, order_id


async def _post_order_journal_entry(db: AsyncSession, order: Mapping[str, Any]) -> None:
    """Auto-post the accounting document for a paid invitation order.

    The host's rials landed in the gateway account and none of them is owed
    back to anyone — an invitation fee is Aeino's revenue outright, unlike a
    gift, where all but the commission is a payable to the host. So the entry
    is the simplest one this system writes: gateway debit / invitation-revenue
    credit, for the whole ``total_fee_rial``.

    Guarded on the *transition*, not on the order's status, so a replayed
    gateway callback cannot write a second document; the accounting layer's own
    source guard is the second line of defence. Best-effort via
    ``svc_try_post_auto_entry`` — a misconfigured account must not turn an
    already-captured payment into a failed callback.
    """
    total_fee = int(order["total_fee_rial"] or 0)
    # A zero-fee order (leftover credit spent while the base fee is zero) never
    # reached the gateway, so there is no money to document.
    if total_fee <= 0:
        return

    from operations.admin.accounting.service import svc_try_post_auto_entry

    order_id = int(order["id"])
    await svc_try_post_auto_entry(
        db,
        journal_type="invitation",
        source_entity_type="invitation_order",
        source_entity_id=order_id,
        description=f"کارمزد دعوت‌نامه — سفارش #{order_id} — مراسم #{int(order['ceremony_id'])}",
        lines=[
            {"account": "gateway", "debit": total_fee},
            {"account": "invitation_revenue", "credit": total_fee},
        ],
        entity_snapshot={
            "order_id": order_id,
            "ceremony_id": int(order["ceremony_id"]),
            "base_fee_rial": int(order["base_fee_rial"] or 0),
            "packages_fee_rial": int(order["packages_fee_rial"] or 0),
            "total_fee_rial": total_fee,
            "credits_granted": int(order["credits_granted"] or 0),
        },
    )


async def svc_expire_order(db: AsyncSession, payment_transaction_id: int) -> int | None:
    """Release an order whose payment failed, without waiting for the sweep."""
    order = await crud_get_order_by_transaction(db, payment_transaction_id)
    if order is None:
        return None
    order_id = int(order["id"])
    if str(order["status"]) == ORDER_PENDING_PAYMENT:
        await crud_release_recipients(db, order_id)
        await crud_update_order(db, order_id, {"status": ORDER_EXPIRED})
        await db.commit()
    return int(order["ceremony_id"])


async def svc_mark_invitation_opened(db: AsyncSession, *, ceremony_id: int, phone: str) -> bool:
    """The guest opened their invitation in the app — show it on the host's list.

    Called by the notification module when an ``invitation.guest`` inbox message
    is read (ADR 0038). It is deliberately keyed on the ceremony and the phone
    rather than on a recipient id: those two are what the notification row
    carries, and `(ceremony_id, phone)` is already the unique identity of a
    guest on a list.

    Takes no user id and checks no ownership, because it is not reachable from a
    request: the caller has already proven the message belongs to the reader by
    loading it through `crud_get_inbox_message`, which filters on
    ``recipient_user_id``. There is no path from a phone number alone to this
    function.

    Does not commit — the caller's transaction owns the read stamp and this
    receipt together, so a rollback loses both or neither.
    """
    marked = await crud_mark_in_app_opened(
        db, ceremony_id=ceremony_id, phone=phone, now=datetime.now(UTC)
    )
    return marked > 0


async def svc_list_orders(db: AsyncSession, ceremony_id: int, user_id: int) -> OrderListOut:
    await _require_owned_ceremony(db, ceremony_id, user_id)
    rows = await crud_list_orders(db, ceremony_id)
    return OrderListOut(
        ceremony_id=ceremony_id,
        orders=[
            OrderOut(
                id=int(r["id"]),
                status=str(r["status"]),
                rendered_body=str(r["rendered_body"]),
                recipient_count_at_purchase=int(r["recipient_count_at_purchase"]),
                per_recipient_fee_rial=_per_recipient_rate(
                    int(r["total_fee_rial"]), int(r["recipient_count_at_purchase"])
                ),
                total_fee_rial=int(r["total_fee_rial"]),
                created_at=r["created_at"],
                paid_at=r["paid_at"],
                dispatch_finished_at=r["dispatch_finished_at"],
            )
            for r in rows
        ],
        status_counts=await crud_recipient_status_counts(db, ceremony_id),
    )


def _per_recipient_rate(total_fee_rial: int, recipient_count: int) -> int:
    """The flat rate a paid order was charged at, for the receipt line.

    ``total ÷ recipients`` is exact for orders priced by the current flat rule.
    An older package-based order may not divide evenly; the receipt still shows
    its true ``total_fee_rial``, so this derived per-guest figure is only a
    display convenience and integer division is fine.
    """
    return total_fee_rial // recipient_count if recipient_count > 0 else 0
