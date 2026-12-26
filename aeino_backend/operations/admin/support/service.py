"""Service — user journey timeline."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.models import User
from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.gift.models import Gift
from operations.payment.models import PAYMENT_PURPOSE_CEREMONY_SETUP, PaymentTransaction
from operations.settlement.models import Settlement

from .schema import JourneyEvent, UserJourneyOut


async def svc_get_user_journey(
    db: AsyncSession, *, user_id: int | None, phone: str | None
) -> UserJourneyOut:
    # Resolve user
    if user_id is not None:
        stmt = select(User).where(User.id == user_id)
    elif phone is not None:
        stmt = select(User).where(User.phone == phone)
    else:
        raise app_error(400, ErrorCode.INVALID_INPUT)

    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)

    events: list[dict[str, Any]] = []

    # ── Ceremonies created ──────────────────────────────────────────────
    ceremonies_rows = (
        await db.execute(
            select(
                Ceremony.id,
                ceremony_display_name_expr().label("display_name"),
                Ceremony.status,
                Ceremony.created_at,
                Ceremony.published_at,
            )
            .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
            .where(Ceremony.host_user_id == user.id)
            .order_by(Ceremony.created_at)
        )
    ).all()

    total_gifts_received = 0
    total_gifts_received_amount = 0
    total_settlements_paid = 0
    total_settlements_paid_amount = 0

    for row in ceremonies_rows:
        events.append(
            {
                "event_type": "ceremony.created",
                "timestamp": row.created_at.isoformat(),
                "label": f"مراسم «{row.display_name}» ثبت شد",
                "ceremony_id": row.id,
                "ceremony_title": row.display_name,
                "amount": None,
                "extra": {"status": row.status},
            }
        )
        if row.published_at:
            events.append(
                {
                    "event_type": "ceremony.published",
                    "timestamp": row.published_at.isoformat(),
                    "label": f"مراسم «{row.display_name}» منتشر شد",
                    "ceremony_id": row.id,
                    "ceremony_title": row.display_name,
                    "amount": None,
                    "extra": {},
                }
            )

    ceremony_ids = [r.id for r in ceremonies_rows]

    # ── Setup fee payments ──────────────────────────────────────────────
    if ceremony_ids:
        txns = (
            await db.execute(
                select(
                    PaymentTransaction.id,
                    PaymentTransaction.ceremony_id,
                    PaymentTransaction.amount,
                    PaymentTransaction.status,
                    PaymentTransaction.created_at,
                    PaymentTransaction.verified_at,
                )
                .where(
                    PaymentTransaction.ceremony_id.in_(ceremony_ids),
                    PaymentTransaction.purpose == PAYMENT_PURPOSE_CEREMONY_SETUP,
                )
                .order_by(PaymentTransaction.created_at)
            )
        ).all()
        for t in txns:
            if t.status == "verified":
                ts = (t.verified_at or t.created_at).isoformat()
                ceremony_title = next(
                    (r.display_name for r in ceremonies_rows if r.id == t.ceremony_id), ""
                )
                events.append(
                    {
                        "event_type": "payment.setup_fee.paid",
                        "timestamp": ts,
                        "label": f"هزینه راه‌اندازی مراسم «{ceremony_title}» پرداخت شد",
                        "ceremony_id": t.ceremony_id,
                        "ceremony_title": ceremony_title,
                        "amount": t.amount,
                        "extra": {"transaction_id": t.id},
                    }
                )

    # ── Gifts received on host's ceremonies ─────────────────────────────
    if ceremony_ids:
        gifts = (
            await db.execute(
                select(
                    Gift.id,
                    Gift.ceremony_id,
                    Gift.amount,
                    Gift.total_paid,
                    Gift.status,
                    Gift.honoree_name,
                    Gift.created_at,
                    Gift.paid_at,
                    Gift.refunded_at,
                    Gift.payment_transaction_id,
                )
                .where(Gift.ceremony_id.in_(ceremony_ids))
                .order_by(Gift.created_at)
            )
        ).all()
        for g in gifts:
            ceremony_title = next(
                (r.display_name for r in ceremonies_rows if r.id == g.ceremony_id), ""
            )
            if g.status == "paid" and g.payment_transaction_id is None:
                # Host-recorded cash gift: a record the host typed, not money
                # received through Aeino — shown, but never in the totals.
                events.append(
                    {
                        "event_type": "gift.cash_recorded",
                        "timestamp": (g.paid_at or g.created_at).isoformat(),
                        "label": f"هدیهٔ نقدی {g.amount:,} ریال توسط میزبان ثبت شد"
                        f" — مراسم «{ceremony_title}»",
                        "ceremony_id": g.ceremony_id,
                        "ceremony_title": ceremony_title,
                        "amount": g.amount,
                        "extra": {"gift_id": g.id, "honoree_name": g.honoree_name},
                    }
                )
            elif g.status in ("paid", "refunded"):
                ts = (g.paid_at or g.created_at).isoformat()
                events.append(
                    {
                        "event_type": "gift.received",
                        "timestamp": ts,
                        "label": f"هدیه {g.amount:,} ریال دریافت شد — مراسم «{ceremony_title}»",
                        "ceremony_id": g.ceremony_id,
                        "ceremony_title": ceremony_title,
                        "amount": g.amount,
                        "extra": {"gift_id": g.id, "honoree_name": g.honoree_name},
                    }
                )
                total_gifts_received += 1
                total_gifts_received_amount += g.amount or 0
            if g.status == "refunded" and g.refunded_at:
                events.append(
                    {
                        "event_type": "gift.refunded",
                        "timestamp": g.refunded_at.isoformat(),
                        "label": f"هدیه {g.amount:,} ریال مسترد شد — مراسم «{ceremony_title}»",
                        "ceremony_id": g.ceremony_id,
                        "ceremony_title": ceremony_title,
                        "amount": g.amount,
                        "extra": {"gift_id": g.id},
                    }
                )

    # ── Settlements ─────────────────────────────────────────────────────
    settlements = (
        await db.execute(
            select(
                Settlement.id,
                Settlement.ceremony_id,
                Settlement.status,
                Settlement.amount,
                Settlement.created_at,
                Settlement.paid_at,
                Settlement.failed_at,
            )
            .where(Settlement.host_user_id == user.id)
            .order_by(Settlement.created_at)
        )
    ).all()

    for s in settlements:
        ceremony_title = next(
            (r.display_name for r in ceremonies_rows if r.id == s.ceremony_id),
            f"مراسم #{s.ceremony_id}" if s.ceremony_id else "کیف پول",
        )
        events.append(
            {
                "event_type": "settlement.requested",
                "timestamp": s.created_at.isoformat(),
                "label": f"درخواست تسویه {s.amount:,} ریال — «{ceremony_title}»",
                "ceremony_id": s.ceremony_id,
                "ceremony_title": ceremony_title,
                "amount": s.amount,
                "extra": {"settlement_id": s.id, "status": s.status},
            }
        )
        if s.status == "paid" and s.paid_at:
            events.append(
                {
                    "event_type": "settlement.paid",
                    "timestamp": s.paid_at.isoformat(),
                    "label": f"تسویه {s.amount:,} ریال پرداخت شد — «{ceremony_title}»",
                    "ceremony_id": s.ceremony_id,
                    "ceremony_title": ceremony_title,
                    "amount": s.amount,
                    "extra": {"settlement_id": s.id},
                }
            )
            total_settlements_paid += 1
            total_settlements_paid_amount += s.amount or 0
        elif s.status == "failed" and s.failed_at:
            events.append(
                {
                    "event_type": "settlement.failed",
                    "timestamp": s.failed_at.isoformat(),
                    "label": f"تسویه {s.amount:,} ریال ناموفق — «{ceremony_title}»",
                    "ceremony_id": s.ceremony_id,
                    "ceremony_title": ceremony_title,
                    "amount": s.amount,
                    "extra": {"settlement_id": s.id},
                }
            )

    # Sort all events chronologically
    events.sort(key=lambda e: e["timestamp"])

    return UserJourneyOut(
        user_id=user.id,
        phone=user.phone,
        full_name=user.full_name,
        national_id=user.national_id,
        kyc_status=user.kyc_status,
        is_active=user.is_active,
        suspended_at=user.suspended_at.isoformat() if user.suspended_at else None,
        created_at=user.created_at.isoformat(),
        events=[JourneyEvent(**e) for e in events],
        total_ceremonies=len(ceremonies_rows),
        total_gifts_received=total_gifts_received,
        total_gifts_received_amount=total_gifts_received_amount,
        total_settlements_paid=total_settlements_paid,
        total_settlements_paid_amount=total_settlements_paid_amount,
    )
