"""Scheduler job: send the guest invitations of every paid order (ADR 0035).

This job owns the whole send lifecycle for invitations — first attempt and
retries alike. It deliberately does *not* reuse ``retry_failed_notifications``,
which handles every other SMS: an invitation retry burns a credit the host paid
for, and teaching the generic job about invitation credit would put a billing
rule inside a module that has no business knowing one. The generic job excludes
``invitation.guest`` rows for the same reason.

Each pass:

  1. Expire orders that never reached the gateway, releasing their recipients.
  2. For each paid/sending order, take the rows that are due — queued, or
     failed with attempts left and their backoff elapsed.
  3. Consume one credit *per successful send*, atomically and FIFO across the
     ceremony's orders. A provider that refuses the call costs an attempt but
     not a credit: the host paid for messages sent, not for calls made.
  4. When the credit runs out, everything still waiting becomes `skipped` and
     the order closes — an under-bought order finishes, it does not hang.

Since ADR 0038 each send also drops the invitation into the guest's Aeino inbox
when their phone owns an account. That copy is free, consumes no credit, and is
written before the SMS attempt so a downed gateway cannot deny it — see
:func:`_deliver_in_app`.

Configuration (SYSTEM_SETTING, all tier 1):
  invitation.dispatch_batch_size        default 50
  invitation.retry_backoff_seconds      default 900
  invitation.order_payment_ttl_minutes  default 30
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from operations.invitation.constants import (
    DEFAULT_DISPATCH_BATCH,
    DEFAULT_ORDER_TTL_MINUTES,
    DEFAULT_RETRY_BACKOFF_SECONDS,
    ORDER_COMPLETED,
    ORDER_EXPIRED,
    ORDER_SENDING,
    SETTING_DISPATCH_BATCH,
    SETTING_ORDER_TTL_MINUTES,
    SETTING_RETRY_BACKOFF_SECONDS,
    STATUS_FAILED,
    STATUS_SENT,
)
from operations.invitation.crud import (
    crud_active_orders,
    crud_consume_credit,
    crud_count_outstanding,
    crud_credit_balance,
    crud_due_recipients,
    crud_mark_in_app_delivered,
    crud_record_attempt,
    crud_release_recipients,
    crud_skip_remaining,
    crud_stale_unpaid_orders,
    crud_update_order,
)
from operations.invitation.service import _read_int_setting
from operations.notification.client import NotificationClient
from operations.notification.service import svc_deliver_invitation_in_app, svc_log_invitation_sms

logger = logging.getLogger(__name__)

# How many orders one pass looks at. Orders are processed in id order, so a
# long-running one cannot starve a newer one for more than a few ticks.
_ORDER_LIMIT = 20

_GUEST_NAME_TOKEN = "{guest_name}"  # noqa: S105 — a template token, not a secret


async def _read_config(db: AsyncSession) -> tuple[int, int, int]:
    """(batch size, retry backoff seconds, unpaid-order TTL minutes)."""
    batch = await _read_int_setting(db, SETTING_DISPATCH_BATCH, DEFAULT_DISPATCH_BATCH)
    backoff = await _read_int_setting(
        db, SETTING_RETRY_BACKOFF_SECONDS, DEFAULT_RETRY_BACKOFF_SECONDS
    )
    ttl = await _read_int_setting(db, SETTING_ORDER_TTL_MINUTES, DEFAULT_ORDER_TTL_MINUTES)
    return (
        batch if batch > 0 else DEFAULT_DISPATCH_BATCH,
        backoff if backoff >= 0 else DEFAULT_RETRY_BACKOFF_SECONDS,
        ttl if ttl > 0 else DEFAULT_ORDER_TTL_MINUTES,
    )


async def _expire_stale_orders(db: AsyncSession, now: datetime, ttl_minutes: int) -> int:
    """Release orders that never got paid, so their guests are free again."""
    cutoff = now - timedelta(minutes=ttl_minutes)
    expired = 0
    for order_id in await crud_stale_unpaid_orders(db, cutoff, _ORDER_LIMIT):
        await crud_release_recipients(db, order_id)
        await crud_update_order(db, order_id, {"status": ORDER_EXPIRED})
        expired += 1
    return expired


async def _deliver_in_app(
    db: AsyncSession,
    *,
    ceremony_id: int,
    recipient_id: int,
    phone: str,
    body: str,
    now: datetime,
) -> None:
    """Put this guest's invitation in their Aeino inbox, if they have one.

    A no-op for the common case — a guest whose phone owns no account. Never
    raises: the SMS is the invitation the host paid for, and a failure to write
    a free second copy must not cost them the attempt or the credit.
    """
    try:
        user_id = await svc_deliver_invitation_in_app(
            db, ceremony_id=ceremony_id, phone=phone, body=body
        )
        if user_id is not None:
            await crud_mark_in_app_delivered(db, recipient_id, user_id=user_id, now=now)
    except Exception as err:
        logger.warning(
            "in-app invitation delivery failed recipient=%s phone=%s err=%s",
            recipient_id,
            phone[:6] + "***",
            err,
        )


async def _dispatch_one_order(
    db: AsyncSession,
    client: NotificationClient,
    order: dict[str, Any],
    *,
    now: datetime,
    batch: int,
    backoff_seconds: int,
) -> int:
    """Send up to ``batch`` messages for one order. Returns how many were tried."""
    order_id = int(order["id"])
    ceremony_id = int(order["ceremony_id"])
    body_template = str(order["rendered_body"])

    if str(order["status"]) != ORDER_SENDING:
        await crud_update_order(db, order_id, {"status": ORDER_SENDING, "dispatch_started_at": now})

    due = await crud_due_recipients(db, order_id, now, batch)
    if not due:
        # Nothing due. Either the order is finished, or every remaining row is
        # still inside its backoff window — only the first closes the order.
        if await crud_count_outstanding(db, order_id) == 0:
            await crud_update_order(
                db, order_id, {"status": ORDER_COMPLETED, "dispatch_finished_at": now}
            )
        return 0

    attempted = 0
    for row in due:
        if await crud_credit_balance(db, ceremony_id) <= 0:
            skipped = await crud_skip_remaining(db, order_id)
            await crud_update_order(
                db, order_id, {"status": ORDER_COMPLETED, "dispatch_finished_at": now}
            )
            logger.warning(
                "invitation order %s ran out of credit — %s recipient(s) skipped",
                order_id,
                skipped,
            )
            return attempted

        recipient_id = int(row["id"])
        phone = str(row["phone"])
        # The only substitution left: everything else was resolved when the
        # host approved the body, and re-rendering here would silently pick up
        # an admin template edit they never agreed to.
        body = body_template.replace(_GUEST_NAME_TOKEN, str(row["full_name"]))
        attempted += 1

        # In-app delivery first, and outside the SMS try/except on purpose: it
        # costs no credit and touches no provider, so a guest with an account
        # must get their invitation in the app even on a pass where the SMS
        # gateway is down. Guarded on `in_app_delivered_at` so a retry — which
        # comes back through this same loop — cannot deliver it twice.
        if row["in_app_delivered_at"] is None:
            await _deliver_in_app(
                db,
                ceremony_id=ceremony_id,
                recipient_id=recipient_id,
                phone=phone,
                body=body,
                now=now,
            )

        try:
            provider_ref = await client.send_text(phone=phone, body=body)
        except Exception as err:
            # No credit burned: nothing was sent. The attempt still counts, so
            # a permanently broken provider cannot loop forever.
            await crud_record_attempt(
                db,
                recipient_id,
                {
                    "status": STATUS_FAILED,
                    "last_error": str(err)[:500],
                    "next_attempt_at": now + timedelta(seconds=backoff_seconds),
                },
            )
            await svc_log_invitation_sms(
                db,
                ceremony_id=ceremony_id,
                phone=phone,
                body=body,
                status="failed",
                error=str(err),
            )
            logger.warning(
                "invitation send failed order=%s recipient=%s phone=%s err=%s",
                order_id,
                recipient_id,
                phone[:6] + "***",
                err,
            )
            continue

        if not await crud_consume_credit(db, ceremony_id):
            # Lost a race for the last credit between the balance check above
            # and here. The message is already out, so the honest thing is to
            # record it as sent and let the next pass close the order.
            logger.warning(
                "invitation order %s sent recipient %s with no credit left to consume",
                order_id,
                recipient_id,
            )

        await crud_record_attempt(
            db,
            recipient_id,
            {"status": STATUS_SENT, "invited_at": now, "next_attempt_at": None, "last_error": None},
        )
        await svc_log_invitation_sms(
            db,
            ceremony_id=ceremony_id,
            phone=phone,
            body=body,
            status="sent",
            provider_ref=provider_ref,
        )

    if await crud_count_outstanding(db, order_id) == 0:
        await crud_update_order(
            db, order_id, {"status": ORDER_COMPLETED, "dispatch_finished_at": now}
        )

    return attempted


async def run_pass(
    db: AsyncSession, *, client: NotificationClient | None = None, now: datetime | None = None
) -> int:
    """One dispatch pass over an already-open session.

    Split from :func:`run_once` so the session is an argument rather than a
    global: the test suite runs every case inside one rolled-back transaction,
    and a job that opens ``AsyncSessionLocal`` itself sees an empty database
    from in there. Money-moving logic that cannot be tested is not a trade worth
    making for one less parameter.
    """
    now = now or datetime.now(UTC)
    client = client or NotificationClient()
    attempted = 0

    batch, backoff_seconds, ttl_minutes = await _read_config(db)
    await _expire_stale_orders(db, now, ttl_minutes)
    await db.commit()

    for order in await crud_active_orders(db, _ORDER_LIMIT):
        try:
            attempted += await _dispatch_one_order(
                db,
                client,
                dict(order),
                now=now,
                batch=batch,
                backoff_seconds=backoff_seconds,
            )
            # Commit per order: one order's bad state must not roll back the
            # sends another order already made — those cost real money.
            await db.commit()
        except Exception:
            await db.rollback()
            logger.exception("invitation dispatch failed for order %s", order["id"])

    return attempted


async def run_once() -> int:
    """Single pass — returns the number of send attempts made."""
    async with AsyncSessionLocal() as session:
        try:
            return await run_pass(session)
        except Exception:
            await session.rollback()
            logger.exception("dispatch_invitations job crashed")
            return 0


__all__ = ["run_once", "run_pass"]
