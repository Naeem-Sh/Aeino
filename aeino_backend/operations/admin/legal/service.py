"""Service — judicial report generation."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.models import User
from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.gift.models import Gift
from operations.settlement.models import Settlement

from .schema import (
    JudicialCeremonyItem,
    JudicialGiftItem,
    JudicialReportOut,
    JudicialSettlementItem,
)


async def svc_get_judicial_report(
    db: AsyncSession,
    *,
    user_id: int | None,
    phone: str | None,
    ceremony_id: int | None,
) -> JudicialReportOut:
    # Resolve user — either direct or via ceremony
    if ceremony_id is not None:
        ceremony_row = (
            await db.execute(select(Ceremony.host_user_id).where(Ceremony.id == ceremony_id))
        ).first()
        if not ceremony_row:
            raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
        target_user_id: int = ceremony_row.host_user_id
    elif user_id is not None:
        target_user_id = user_id
    elif phone is not None:
        row = (await db.execute(select(User.id).where(User.phone == phone))).first()
        if not row:
            raise app_error(404, ErrorCode.USER_NOT_FOUND)
        target_user_id = row.id
    else:
        raise app_error(400, ErrorCode.INVALID_INPUT)

    user = (await db.execute(select(User).where(User.id == target_user_id))).scalar_one_or_none()
    if user is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)

    # Fetch ceremonies
    ceremony_filter = [Ceremony.host_user_id == user.id]
    if ceremony_id is not None:
        ceremony_filter.append(Ceremony.id == ceremony_id)

    # The ceremony's name is derived (see operations/ceremony/naming.py), so it
    # is selected alongside the entity rather than read off a stored column.
    ceremonies_rows = (
        await db.execute(
            select(Ceremony, ceremony_display_name_expr().label("display_name"))
            .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
            .where(*ceremony_filter)
            # id as a stable tiebreaker — ceremonies created in the same tx share
            # a created_at, and a judicial report must order deterministically.
            .order_by(Ceremony.created_at, Ceremony.id)
        )
    ).all()

    report_ceremonies: list[JudicialCeremonyItem] = []
    summary_total_gifts_paid = 0
    summary_total_gift_amount = 0
    summary_total_commission = 0
    summary_total_settled = 0

    for c, ceremony_display_name in ceremonies_rows:
        # Gifts on this ceremony
        gifts_rows = (
            (
                await db.execute(
                    select(Gift).where(Gift.ceremony_id == c.id).order_by(Gift.created_at)
                )
            )
            .scalars()
            .all()
        )

        gift_items: list[JudicialGiftItem] = []
        ceremony_total_paid = 0
        ceremony_commission = 0
        for g in gifts_rows:
            gift_items.append(
                JudicialGiftItem(
                    gift_id=g.id,
                    amount=g.amount,
                    commission_amount=g.commission_amount,
                    total_paid=g.total_paid,
                    status=g.status,
                    honoree_name=g.honoree_name,
                    honoree_phone=g.honoree_phone,
                    paid_at=g.paid_at.isoformat() if g.paid_at else None,
                    refunded_at=g.refunded_at.isoformat() if g.refunded_at else None,
                    created_at=g.created_at.isoformat(),
                    is_cash_gift=g.payment_transaction_id is None and g.status == "paid",
                )
            )
            # Cash gifts are records the host typed; the totals report money
            # that actually passed through Aeino.
            if g.status in ("paid", "refunded") and g.payment_transaction_id is not None:
                ceremony_total_paid += g.amount or 0
                ceremony_commission += g.commission_amount or 0
                summary_total_gifts_paid += 1

        summary_total_gift_amount += ceremony_total_paid
        summary_total_commission += ceremony_commission

        # Settlements on this ceremony
        settlements_rows = (
            (
                await db.execute(
                    select(Settlement)
                    .where(Settlement.ceremony_id == c.id)
                    .order_by(Settlement.created_at)
                )
            )
            .scalars()
            .all()
        )

        settlement_items: list[JudicialSettlementItem] = []
        for s in settlements_rows:
            settlement_items.append(
                JudicialSettlementItem(
                    settlement_id=s.id,
                    amount=s.amount,
                    status=s.status,
                    iban_snapshot=s.iban_snapshot,
                    bank_account_name_snapshot=s.bank_account_name_snapshot,
                    created_at=s.created_at.isoformat(),
                    processed_at=s.paid_at.isoformat()
                    if s.paid_at
                    else (s.failed_at.isoformat() if s.failed_at else None),
                )
            )
            if s.status == "paid":
                summary_total_settled += s.amount or 0

        report_ceremonies.append(
            JudicialCeremonyItem(
                ceremony_id=c.id,
                display_name=ceremony_display_name,
                event_date=str(c.event_date),
                status=c.status,
                slug=c.slug,
                beneficiary_primary_name=c.beneficiary_primary_name,
                beneficiary_primary_national_id=c.beneficiary_primary_national_id,
                beneficiary_secondary_name=c.beneficiary_secondary_name,
                published_at=c.published_at.isoformat() if c.published_at else None,
                created_at=c.created_at.isoformat(),
                total_gifts=len(gift_items),
                total_paid_amount=ceremony_total_paid,
                total_commission=ceremony_commission,
                settlements=settlement_items,
                gifts=gift_items,
            )
        )

    report_type = "ceremony" if ceremony_id else "user"

    return JudicialReportOut(
        generated_at=datetime.now(tz=UTC).isoformat(),
        report_type=report_type,
        user_id=user.id,
        phone=user.phone,
        full_name=user.full_name,
        national_id=user.national_id,
        birth_date=str(user.birth_date) if user.birth_date else None,
        kyc_status=user.kyc_status,
        iban=user.iban,
        bank_account_name=user.bank_account_name,
        account_created_at=user.created_at.isoformat(),
        ceremonies=report_ceremonies,
        summary_total_ceremonies=len(report_ceremonies),
        summary_total_gifts_paid=summary_total_gifts_paid,
        summary_total_gift_amount=summary_total_gift_amount,
        summary_total_commission=summary_total_commission,
        summary_total_settled=summary_total_settled,
    )
