"""Service layer for admin settlement management."""

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_get_settlement_detail,
    crud_get_settlement_status,
    crud_list_settlements_admin,
    crud_update_settlement_status,
)

if TYPE_CHECKING:
    from .schema import MarkFailedIn, MarkPaidIn

logger = logging.getLogger(__name__)


async def svc_list_settlements_admin(
    db: AsyncSession, status: str | None, page: int, page_size: int
) -> tuple[list[dict[str, object]], int]:
    return await crud_list_settlements_admin(db, status, page, page_size)


async def svc_get_settlement_detail(db: AsyncSession, settlement_id: int) -> dict[str, object]:
    data = await crud_get_settlement_detail(db, settlement_id)
    if not data:
        raise app_error(404, ErrorCode.SETTLEMENT_NOT_FOUND)
    return data


async def svc_manual_trigger_settlement(db: AsyncSession, settlement_id: int) -> None:
    current = await crud_get_settlement_status(db, settlement_id)
    if current is None:
        raise app_error(404, ErrorCode.SETTLEMENT_NOT_FOUND)
    if current != "requested":
        raise app_error(422, ErrorCode.SETTLEMENT_INVALID_STATE)
    await crud_update_settlement_status(
        db, settlement_id, "processing", {"processed_at": datetime.now(UTC)}
    )


async def svc_mark_settlement_paid(
    db: AsyncSession, settlement_id: int, payload: "MarkPaidIn"
) -> None:
    current = await crud_get_settlement_status(db, settlement_id)
    if current is None:
        raise app_error(404, ErrorCode.SETTLEMENT_NOT_FOUND)
    if current != "processing":
        raise app_error(422, ErrorCode.SETTLEMENT_INVALID_STATE)

    # Backstop against double-spend: refuse to release money if any gift in this
    # settlement is also claimed by another non-failed settlement. The advisory
    # lock at request time should make this impossible, but a pre-lock record or
    # a manual DB edit could still produce an overlap — never pay it out blindly.
    from operations.settlement.crud import (
        crud_settlement_has_non_gateway_gifts,
        crud_settlement_has_overlapping_gifts,
    )

    if await crud_settlement_has_overlapping_gifts(db, settlement_id=settlement_id):
        raise app_error(409, ErrorCode.SETTLEMENT_GIFT_OVERLAP)

    # Backstop against paying out money Aeino never received: a settlement
    # requested before cash gifts were excluded from collection may still hold
    # a host-recorded cash gift. Mark it failed so the host can re-request —
    # the new request collects gateway-paid gifts only.
    if await crud_settlement_has_non_gateway_gifts(db, settlement_id=settlement_id):
        raise app_error(409, ErrorCode.SETTLEMENT_NON_GATEWAY_GIFT)

    extra: dict[str, object] = {"paid_at": datetime.now(UTC)}
    if payload.note:
        extra["admin_note"] = payload.note
    await crud_update_settlement_status(db, settlement_id, "paid", extra)

    # Auto-post the settlement accounting document: host-payable debit (we no
    # longer owe the host) / company-bank credit (money left our account).
    # See ACCOUNTING_GUIDE example 3. Best-effort — never blocks the payout.
    from sqlalchemy import select as _select

    from operations.settlement.models import Settlement as _Settlement

    settlement_amount = (
        await db.execute(_select(_Settlement.amount).where(_Settlement.id == settlement_id))
    ).scalar_one_or_none()
    if settlement_amount is not None:
        from operations.admin.accounting.service import svc_try_post_auto_entry

        await svc_try_post_auto_entry(
            db,
            journal_type="settlement",
            source_entity_type="settlement",
            source_entity_id=settlement_id,
            description=f"تسویه به میزبان — تسویه #{settlement_id}",
            lines=[
                {"account": "host_payable", "debit": int(settlement_amount)},
                {"account": "company_bank", "credit": int(settlement_amount)},
            ],
            entity_snapshot={"settlement_id": settlement_id, "amount": int(settlement_amount)},
        )

    # Invalidate the host's cached wallet balance so the withdrawal is reflected
    # immediately on the next /api/wallet/balance request.
    try:
        from sqlalchemy import select

        from operations.settlement.models import Settlement
        from operations.wallet.service import invalidate_wallet_balance_cache

        row = await db.execute(
            select(Settlement.host_user_id).where(Settlement.id == settlement_id)
        )
        host_id = row.scalar_one_or_none()
        if host_id is not None:
            await invalidate_wallet_balance_cache(int(host_id))
    except Exception:  # pragma: no cover  # noqa: S110  # log1: ignore
        pass

    # Notify the host their withdrawal was paid (SMS + push). Fire-and-forget so a
    # downed SMS gateway can't roll back the payout; the bg task opens its own
    # session and reads only committed host/ceremony rows, amount travels in the
    # snapshot.
    await _schedule_settlement_notification(db, settlement_id, failure_reason=None)


async def _schedule_settlement_notification(
    db: AsyncSession, settlement_id: int, *, failure_reason: str | None
) -> None:
    """Fire-and-forget host notification for a settlement status change.

    ``failure_reason is None`` selects the paid dispatcher; a non-None value
    selects the failed dispatcher and travels in the snapshot (it was just
    written and is not yet committed for a fresh session to read). Never raises.
    """
    try:
        from sqlalchemy import select

        from operations.notification.service import (
            svc_dispatch_settlement_failed_bg,
            svc_dispatch_settlement_paid_bg,
        )
        from operations.settlement.models import Settlement

        srow = (
            (
                await db.execute(
                    select(
                        Settlement.host_user_id,
                        Settlement.ceremony_id,
                        Settlement.amount,
                    ).where(Settlement.id == settlement_id)
                )
            )
            .mappings()
            .first()
        )
        if srow is None:
            return

        snapshot = {
            "id": settlement_id,
            "host_user_id": int(srow["host_user_id"]),
            "ceremony_id": srow["ceremony_id"],
            "amount": int(srow["amount"]),
            "failure_reason": failure_reason,
        }
        dispatcher = (
            svc_dispatch_settlement_failed_bg
            if failure_reason is not None
            else svc_dispatch_settlement_paid_bg
        )
        asyncio.ensure_future(dispatcher(snapshot))  # noqa: RUF006
    except Exception as err:  # pragma: no cover - defensive
        logger.warning(
            "Could not schedule settlement notification for settlement %s: %s",
            settlement_id,
            err,
        )


async def svc_mark_settlement_failed(
    db: AsyncSession, settlement_id: int, payload: "MarkFailedIn"
) -> None:
    current = await crud_get_settlement_status(db, settlement_id)
    if current is None:
        raise app_error(404, ErrorCode.SETTLEMENT_NOT_FOUND)
    if current not in ("requested", "processing"):
        raise app_error(422, ErrorCode.SETTLEMENT_INVALID_STATE)
    await crud_update_settlement_status(
        db,
        settlement_id,
        "failed",
        {"failed_at": datetime.now(UTC), "failure_reason": payload.reason},
    )

    # Notify the host their withdrawal request failed (SMS + push). Fire-and-forget.
    await _schedule_settlement_notification(db, settlement_id, failure_reason=payload.reason)
