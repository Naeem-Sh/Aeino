"""Service layer for admin refund management.

Two-step flow:
  - Amounts <= refund.auto_approval_threshold_rial (default 5_000_000):
    auto-approved immediately, gift.status set to 'refunded' in the same call.
  - Amounts > threshold:
    RefundRequest created with status='pending_approval'; a second admin must
    call svc_approve_refund or svc_reject_refund. Maker-checker: the admin who
    initiated the request can neither approve nor reject it, whatever their
    role — super_admin included (see _ensure_second_admin).
"""

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.admin.audit.writer import record_admin_action

from .crud import (
    crud_create_refund_request,
    crud_get_refund_by_gift,
    crud_get_refund_request,
    crud_get_refund_status,
    crud_list_refunds_admin,
    crud_update_refund_status,
)

if TYPE_CHECKING:
    from .schema import RefundApproveIn, RefundInitiateIn, RefundRejectIn

logger = logging.getLogger(__name__)

_DEFAULT_AUTO_APPROVAL_THRESHOLD = 5_000_000  # 500,000 Toman fallback


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        val = row["value"]
        return int(val) if isinstance(val, int) else int(str(val))
    except Exception as err:
        logger.debug("Could not read system_setting '%s' (using default): %s", key, err)
        return default


async def _get_gift(db: AsyncSession, gift_id: int) -> dict[str, Any] | None:
    from operations.gift.models import Gift

    row = (
        (
            await db.execute(
                select(
                    Gift.id,
                    Gift.status,
                    Gift.total_paid,
                    Gift.ceremony_id,
                    Gift.payer_user_id,
                    Gift.payment_transaction_id,
                ).where(Gift.id == gift_id)
            )
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


async def _mark_gift_refunded(db: AsyncSession, gift_id: int) -> None:
    from operations.gift.models import Gift

    await db.execute(
        update(Gift)
        .where(Gift.id == gift_id)
        .values(status="refunded", refunded_at=datetime.now(UTC))
    )


async def _post_refund_side_effects(db: AsyncSession, gift_id: int) -> None:
    """Fire the payer-facing SMS and invalidate the host's wallet-balance cache.

    Called after a gift transitions to 'refunded' (both the auto-approve and
    the second-admin-approval paths). Two side effects:

      1. One SMS to the payer announcing the refund (fire-and-forget — the
         admin response must not wait on the SMS provider).
      2. Wallet-balance cache invalidation for the ceremony's host, so the
         next /api/wallet/balance read reflects the now-removed paid gift.
         Done inline (same pattern as the gift-paid flow) — the refund row
         change has not committed yet, but the cache key is simply dropped and
         recomputed lazily on next read.

    Neither side effect may raise: a missed SMS or a Redis hiccup must not roll
    back the refund itself.
    """
    from operations.gift.crud import crud_get_gift_by_id

    gift_row = await crud_get_gift_by_id(db, gift_id)
    if gift_row is None:
        logger.warning("Post-refund side effects skipped — gift %s vanished", gift_id)
        return

    ceremony_id = int(gift_row["ceremony_id"])

    # 1. Payer SMS (fire-and-forget, own session inside the bg coroutine).
    try:
        from operations.notification.service import svc_dispatch_gift_refunded_bg

        asyncio.ensure_future(svc_dispatch_gift_refunded_bg(dict(gift_row)))  # noqa: RUF006
    except Exception as err:  # pragma: no cover - defensive
        logger.warning("Could not schedule refund SMS for gift %s: %s", gift_id, err)

    # 2. Wallet-balance cache invalidation for the host.
    try:
        from operations.wallet.service import invalidate_wallet_balance_for_ceremony

        await invalidate_wallet_balance_for_ceremony(db, ceremony_id)
    except Exception as err:  # pragma: no cover - defensive
        logger.warning(
            "Wallet cache invalidation crashed for ceremony %s (refund of gift %s): %s",
            ceremony_id,
            gift_id,
            err,
        )

    # 3. Ceremony stats cache so the host sees corrected totals immediately.
    try:
        from redis_cache import cache_delete

        await cache_delete(f"ceremony:stats:{ceremony_id}")
    except Exception as err:  # pragma: no cover - defensive
        logger.debug("Stats cache delete failed (non-fatal): %s", err)

    # 4. SSE for the host dashboard so the gift list and wallet balance refresh
    #    without a manual page reload. Not broadcast to the public ceremony wall.
    try:
        from operations.realtime.publisher import publish_gift_event

        await publish_gift_event(
            ceremony_id,
            "gift_refunded",
            {"gift_id": gift_id},
        )
    except Exception as err:  # pragma: no cover - defensive
        logger.warning("SSE gift_refunded publish failed for gift %s: %s", gift_id, err)


async def _post_refund_journal_entry(db: AsyncSession, refund_id: int, amount: int) -> None:
    """Auto-post the refund accounting document: host-payable debit (we no longer
    owe the host) / gateway credit (money returned to the guest).

    See ACCOUNTING_GUIDE example 4. Best-effort — a missed entry must not roll
    back the refund. Idempotent per refund via the accounting source guard.
    """
    from operations.admin.accounting.service import svc_try_post_auto_entry

    await svc_try_post_auto_entry(
        db,
        journal_type="refund",
        source_entity_type="refund",
        source_entity_id=refund_id,
        description=f"بازگشت وجه — درخواست #{refund_id}",
        lines=[
            {"account": "host_payable", "debit": int(amount)},
            {"account": "gateway", "credit": int(amount)},
        ],
        entity_snapshot={"refund_id": refund_id, "amount": int(amount)},
    )


def _ensure_second_admin(refund: dict[str, object], admin_id: int) -> None:
    """Four-eyes rule on the second step: the decider must not be the initiator.

    Enforced in the service rather than as a router dependency so no caller —
    and no role, super_admin included — can reach the transition without it.
    Rejection is gated the same way, so approved_by_admin_id on any decided
    request always names a second person.
    """
    if int(str(refund["requested_by_admin_id"])) == admin_id:
        raise app_error(403, ErrorCode.REFUND_SELF_APPROVAL_FORBIDDEN)


async def svc_initiate_refund(
    db: AsyncSession,
    gift_id: int,
    payload: "RefundInitiateIn",
    admin_id: int,
) -> dict[str, Any]:
    """Create a refund request for a paid gift.

    Returns the created RefundRequest dict (status may be 'approved' for
    auto-approved below-threshold cases, or 'pending_approval' for above).
    """
    gift = await _get_gift(db, gift_id)
    if gift is None:
        raise app_error(404, ErrorCode.REFUND_GIFT_NOT_PAID)

    # Check for existing refund BEFORE status check — "already has a refund"
    # is more specific than "gift is not paid" and helps ops understand state.
    existing = await crud_get_refund_by_gift(db, gift_id)
    if existing and existing["status"] in ("pending_approval", "approved"):
        raise app_error(409, ErrorCode.REFUND_ALREADY_EXISTS)

    if gift["status"] != "paid":
        raise app_error(422, ErrorCode.REFUND_GIFT_NOT_PAID)

    # A host-recorded cash gift never passed through the gateway: there is no
    # guest payment to return, and refunding it would pay out platform money.
    if gift["payment_transaction_id"] is None:
        raise app_error(422, ErrorCode.REFUND_CASH_GIFT)

    # Guard against settle-then-refund double payout: if this gift is already in
    # a non-failed settlement, the money is in-flight or already paid to the host.
    # Refunding the guest now would pay the same amount out twice with no recovery
    # path — the host must have the settlement failed/reversed first.
    from operations.settlement.crud import crud_gift_in_active_settlement

    if await crud_gift_in_active_settlement(db, gift_id=gift_id):
        raise app_error(409, ErrorCode.REFUND_GIFT_ALREADY_SETTLED)

    threshold = await _read_int_setting(
        db, "refund.auto_approval_threshold_rial", _DEFAULT_AUTO_APPROVAL_THRESHOLD
    )

    amount = int(gift["total_paid"])
    auto_approve = amount <= threshold

    now = datetime.now(UTC)
    status = "approved" if auto_approve else "pending_approval"

    row_data: dict[str, Any] = {
        "gift_id": gift_id,
        "amount_snapshot": amount,
        "status": status,
        "reason": payload.reason,
        "requested_by_admin_id": admin_id,
    }
    if auto_approve:
        row_data["approved_by_admin_id"] = admin_id
        row_data["approved_at"] = now

    refund_id = await crud_create_refund_request(db, row_data)

    if auto_approve:
        await _mark_gift_refunded(db, gift_id)
        await _post_refund_journal_entry(db, refund_id, amount)
        await _post_refund_side_effects(db, gift_id)
        await record_admin_action(
            actor_user_id=admin_id,
            action="admin.refund.gift_marked_refunded",
            resource_type="gift",
            resource_id=gift_id,
            request_method="POST",
            request_path="/api/admin/refund/initiate",
            metadata={"refund_id": refund_id, "amount_snapshot": amount, "via": "auto_approve"},
        )
        logger.info(
            "Refund auto-approved: refund_id=%s gift_id=%s amount=%s admin=%s",
            refund_id,
            gift_id,
            amount,
            admin_id,
        )
    else:
        logger.info(
            "Refund pending approval: refund_id=%s gift_id=%s amount=%s admin=%s",
            refund_id,
            gift_id,
            amount,
            admin_id,
        )

    result = await crud_get_refund_request(db, refund_id)
    return result  # type: ignore[return-value]


async def svc_approve_refund(
    db: AsyncSession,
    refund_id: int,
    payload: "RefundApproveIn",
    admin_id: int,
) -> None:
    current = await crud_get_refund_status(db, refund_id)
    if current is None:
        raise app_error(404, ErrorCode.REFUND_NOT_FOUND)
    if current != "pending_approval":
        raise app_error(422, ErrorCode.REFUND_INVALID_STATE)

    refund = await crud_get_refund_request(db, refund_id)
    if refund is None:
        raise app_error(404, ErrorCode.REFUND_NOT_FOUND)
    _ensure_second_admin(refund, admin_id)

    # Re-checked here, not only at initiation: a refund request opened on a
    # cash gift before initiation rejected them must not be approvable.
    gift = await _get_gift(db, int(refund["gift_id"]))  # type: ignore[call-overload]
    if gift is None or gift["payment_transaction_id"] is None:
        raise app_error(422, ErrorCode.REFUND_CASH_GIFT)

    now = datetime.now(UTC)
    extra: dict[str, Any] = {
        "approved_at": now,
        "approved_by_admin_id": admin_id,
    }
    if payload.note:
        extra["admin_note"] = payload.note

    if not await crud_update_refund_status(db, refund_id, "pending_approval", "approved", extra):
        raise app_error(422, ErrorCode.REFUND_INVALID_STATE)
    gift_id = int(refund["gift_id"])  # type: ignore[call-overload]
    await _mark_gift_refunded(db, gift_id)
    await _post_refund_journal_entry(db, refund_id, int(refund["amount_snapshot"]))  # type: ignore[call-overload]
    await _post_refund_side_effects(db, gift_id)
    await record_admin_action(
        actor_user_id=admin_id,
        action="admin.refund.gift_marked_refunded",
        resource_type="gift",
        resource_id=gift_id,
        request_method="POST",
        request_path="/api/admin/refund/approve",
        metadata={"refund_id": refund_id, "via": "admin_approval"},
    )


async def svc_reject_refund(
    db: AsyncSession,
    refund_id: int,
    payload: "RefundRejectIn",
    admin_id: int,
) -> None:
    refund = await crud_get_refund_request(db, refund_id)
    if refund is None:
        raise app_error(404, ErrorCode.REFUND_NOT_FOUND)
    if refund["status"] != "pending_approval":
        raise app_error(422, ErrorCode.REFUND_INVALID_STATE)
    _ensure_second_admin(refund, admin_id)

    rejected = await crud_update_refund_status(
        db,
        refund_id,
        "pending_approval",
        "rejected",
        {
            "rejected_at": datetime.now(UTC),
            "approved_by_admin_id": admin_id,
            "admin_note": payload.note,
        },
    )
    if not rejected:
        raise app_error(422, ErrorCode.REFUND_INVALID_STATE)


async def svc_get_refund_detail(db: AsyncSession, refund_id: int) -> dict[str, Any]:
    data = await crud_get_refund_request(db, refund_id)
    if not data:
        raise app_error(404, ErrorCode.REFUND_NOT_FOUND)
    return data


async def svc_list_refunds_admin(
    db: AsyncSession,
    status: str | None,
    page: int,
    page_size: int,
) -> tuple[list[dict[str, Any]], int]:
    return await crud_list_refunds_admin(db, status, page, page_size)
