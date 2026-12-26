"""Revenue summary + reconciliation service for admin finance dashboard."""

from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from operations.ceremony.models import Ceremony
from operations.gift.models import Gift
from operations.gift.predicates import gift_is_gateway_backed, gift_is_gateway_paid
from operations.payment.models import (
    PAYMENT_PURPOSE_CEREMONY_SETUP,
    PAYMENT_PURPOSE_GIFT,
    PAYMENT_PURPOSE_INVITATION,
    PaymentTransaction,
)

from .schema import (
    CeremonyRevenueItem,
    CeremonyRevenueOut,
    ReconciliationDiscrepancyItem,
    ReconciliationOut,
    RevenueBreakdownItem,
    RevenueBreakdownOut,
)

#: The revenue tiles a drill-down exists for. Typed as a Literal so the
#: route signature and the service agree without a cast at the boundary.
BreakdownKind = Literal["setup_fee", "gift_commission", "invitation_fee"]

BREAKDOWN_SETUP_FEE: BreakdownKind = "setup_fee"
BREAKDOWN_GIFT_COMMISSION: BreakdownKind = "gift_commission"
BREAKDOWN_INVITATION_FEE: BreakdownKind = "invitation_fee"

#: Every kind the drill-down accepts, so the route can validate a query value
#: against one list instead of an if/else chain that silently falls through to
#: the setup-fee branch when a new kind is added.
BREAKDOWN_KINDS: frozenset[str] = frozenset(
    {BREAKDOWN_SETUP_FEE, BREAKDOWN_GIFT_COMMISSION, BREAKDOWN_INVITATION_FEE}
)


def _period_bounds(from_date: date, to_date: date) -> tuple[datetime, datetime]:
    """The half-open-ish window every finance query shares.

    Extracted so the breakdown behind a tile is filtered by exactly the same
    bounds the tile was computed from — a drill-down whose rows do not add up
    to the number that was clicked is worse than no drill-down.
    """
    return (
        datetime(from_date.year, from_date.month, from_date.day, 0, 0, 0, tzinfo=UTC),
        datetime(to_date.year, to_date.month, to_date.day, 23, 59, 59, tzinfo=UTC),
    )


#: The instant a payment became revenue, and the only column the finance
#: dashboard filters a period on (ADR 0030).
#:
#: ``created_at`` is when a payment was *attempted*, which is a different event:
#: a guest who opens the gateway at 23:55 on the last day of the month and pays
#: at 00:03 booked revenue in the new month, and a payment attempted inside the
#: period but never completed is not revenue at all. Both timestamps are written
#: in the same UPDATE as the status they belong to, so a ``verified`` row always
#: carries ``verified_at`` and a ``paid`` row always carries ``paid_at`` — the
#: filter cannot silently drop revenue for want of a stamp.
#:
#: This is also the pair ``svc_get_reconciliation`` has always used, so the
#: dashboard and the reconciliation report now answer for the same window.
_TXN_VERIFIED_AT = PaymentTransaction.verified_at
_GIFT_PAID_AT = Gift.paid_at


async def svc_get_revenue_summary(
    db: AsyncSession, from_date: date, to_date: date
) -> dict[str, Any]:
    from_dt, to_dt = _period_bounds(from_date, to_date)

    setup_fee_total = (
        await db.execute(
            select(func.coalesce(func.sum(PaymentTransaction.amount), 0)).where(
                PaymentTransaction.purpose == PAYMENT_PURPOSE_CEREMONY_SETUP,
                PaymentTransaction.status == "verified",
                _TXN_VERIFIED_AT >= from_dt,
                _TXN_VERIFIED_AT <= to_dt,
            )
        )
    ).scalar() or 0

    # The third fee Aeino charges (ADR 0035). Read off the payment transaction
    # rather than off `invitation_orders.total_fee_rial` for the same reason the
    # setup fee is: the transaction is what the gateway actually settled, and it
    # carries the `verified_at` this whole dashboard filters a period on.
    invitation_fee_total = (
        await db.execute(
            select(func.coalesce(func.sum(PaymentTransaction.amount), 0)).where(
                PaymentTransaction.purpose == PAYMENT_PURPOSE_INVITATION,
                PaymentTransaction.status == "verified",
                _TXN_VERIFIED_AT >= from_dt,
                _TXN_VERIFIED_AT <= to_dt,
            )
        )
    ).scalar() or 0

    gift_commission_total = (
        await db.execute(
            select(func.coalesce(func.sum(Gift.commission_amount), 0)).where(
                gift_is_gateway_paid(),
                _GIFT_PAID_AT >= from_dt,
                _GIFT_PAID_AT <= to_dt,
            )
        )
    ).scalar() or 0

    period_gift_count = (
        await db.execute(
            select(func.count(Gift.id)).where(
                gift_is_gateway_paid(),
                _GIFT_PAID_AT >= from_dt,
                _GIFT_PAID_AT <= to_dt,
            )
        )
    ).scalar() or 0

    period_ceremony_count = (
        await db.execute(
            select(func.count(Ceremony.id)).where(
                Ceremony.published_at >= from_dt,
                Ceremony.published_at <= to_dt,
            )
        )
    ).scalar() or 0

    return {
        "from_date": str(from_date),
        "to_date": str(to_date),
        "setup_fee_total": int(setup_fee_total),
        "gift_commission_total": int(gift_commission_total),
        "invitation_fee_total": int(invitation_fee_total),
        "period_gift_count": int(period_gift_count),
        "period_ceremony_count": int(period_ceremony_count),
    }


async def svc_get_reconciliation(
    db: AsyncSession, from_date: date, to_date: date
) -> ReconciliationOut:
    from_dt, to_dt = _period_bounds(from_date, to_date)

    # ── Gift-payment side ────────────────────────────────────────────────
    paid_gifts = (
        await db.execute(
            select(Gift.id, Gift.total_paid, Gift.status).where(
                Gift.status.in_(("paid", "refunded")),
                # Cash gifts never had a transaction to reconcile against;
                # listing them as `missing_txn` buried real discrepancies.
                gift_is_gateway_backed(),
                _GIFT_PAID_AT >= from_dt,
                _GIFT_PAID_AT <= to_dt,
            )
        )
    ).all()

    paid_gifts_db_total = sum(g.total_paid or 0 for g in paid_gifts)
    paid_gifts_count = len(paid_gifts)
    paid_gift_ids = {g.id for g in paid_gifts}

    verified_gift_txns = (
        await db.execute(
            select(
                PaymentTransaction.id, PaymentTransaction.gift_id, PaymentTransaction.amount
            ).where(
                PaymentTransaction.purpose == PAYMENT_PURPOSE_GIFT,
                PaymentTransaction.status == "verified",
                _TXN_VERIFIED_AT >= from_dt,
                _TXN_VERIFIED_AT <= to_dt,
            )
        )
    ).all()

    verified_gift_txns_total = sum(t.amount or 0 for t in verified_gift_txns)
    verified_gift_txns_count = len(verified_gift_txns)
    txns_by_gift_id: dict[int, Any] = {t.gift_id: t for t in verified_gift_txns if t.gift_id}

    # ── Mutual-reference consistency ─────────────────────────────────────
    # `gifts.payment_transaction_id` and `payment_transactions.gift_id` are
    # both loose (no FK — ADR 0008/0016 §3), so nothing stops them drifting.
    # `gift_id` only ever names the *primary* gift of a transaction (siblings
    # in a multi-gift/co-contributor payment share the transaction but are
    # never its `gift_id` — gift/service.py svc_initiate_gift step 7-8), so
    # the only invariant that must hold is: the primary gift's own
    # `payment_transaction_id` points back at this same transaction. Checking
    # every gift that merely points at a shared transaction would flag every
    # sibling as a false positive.
    primary_gift_ids = {t.gift_id for t in verified_gift_txns if t.gift_id}
    mutual_ref_mismatch_count = 0
    if primary_gift_ids:
        primary_gift_back_refs = (
            await db.execute(
                select(Gift.id, Gift.payment_transaction_id).where(Gift.id.in_(primary_gift_ids))
            )
        ).all()
        back_ref_by_gift_id = {g.id: g.payment_transaction_id for g in primary_gift_back_refs}
        mutual_ref_mismatch_count = sum(
            1
            for t in verified_gift_txns
            if t.gift_id and back_ref_by_gift_id.get(t.gift_id) != t.id
        )

    # ── Setup-fee side ───────────────────────────────────────────────────
    # aggregate queries always return exactly one row — use .one() so mypy sees non-None
    setup_fee_ceremonies = (
        await db.execute(
            select(
                func.count(Ceremony.id), func.coalesce(func.sum(Ceremony.setup_fee_amount), 0)
            ).where(
                Ceremony.published_at >= from_dt,
                Ceremony.published_at <= to_dt,
            )
        )
    ).one()
    setup_fee_db_count = int(setup_fee_ceremonies[0] or 0)
    setup_fee_db_total = int(setup_fee_ceremonies[1] or 0)

    setup_fee_txns = (
        await db.execute(
            select(
                func.count(PaymentTransaction.id),
                func.coalesce(func.sum(PaymentTransaction.amount), 0),
            ).where(
                PaymentTransaction.purpose == PAYMENT_PURPOSE_CEREMONY_SETUP,
                PaymentTransaction.status == "verified",
                _TXN_VERIFIED_AT >= from_dt,
                _TXN_VERIFIED_AT <= to_dt,
            )
        )
    ).one()
    setup_fee_txns_count = int(setup_fee_txns[0] or 0)
    setup_fee_txns_total = int(setup_fee_txns[1] or 0)

    # ── Suspicious items ─────────────────────────────────────────────────
    suspicious: list[ReconciliationDiscrepancyItem] = []

    # Paid gifts without a matching verified transaction
    for g in paid_gifts:
        txn = txns_by_gift_id.get(g.id)
        if txn is None:
            suspicious.append(
                ReconciliationDiscrepancyItem(
                    gift_id=g.id,
                    gift_amount_rial=g.total_paid,
                    gift_status=g.status,
                    txn_id=None,
                    txn_amount=None,
                    txn_status=None,
                    discrepancy_type="missing_txn",
                )
            )
        elif txn.amount != g.total_paid:
            suspicious.append(
                ReconciliationDiscrepancyItem(
                    gift_id=g.id,
                    gift_amount_rial=g.total_paid,
                    gift_status=g.status,
                    txn_id=txn.id,
                    txn_amount=txn.amount,
                    txn_status="verified",
                    discrepancy_type="amount_mismatch",
                )
            )

    # Verified transactions with no matching paid gift in our DB
    for t in verified_gift_txns:
        if t.gift_id and t.gift_id not in paid_gift_ids:
            suspicious.append(
                ReconciliationDiscrepancyItem(
                    gift_id=t.gift_id or 0,
                    gift_amount_rial=0,
                    gift_status="unknown",
                    txn_id=t.id,
                    txn_amount=t.amount,
                    txn_status="verified",
                    discrepancy_type="unmatched_txn",
                )
            )

    return ReconciliationOut(
        from_date=str(from_date),
        to_date=str(to_date),
        paid_gifts_count=paid_gifts_count,
        paid_gifts_db_total=paid_gifts_db_total,
        verified_gift_txns_count=verified_gift_txns_count,
        verified_gift_txns_total=verified_gift_txns_total,
        gift_discrepancy=paid_gifts_db_total - verified_gift_txns_total,
        setup_fee_db_count=setup_fee_db_count,
        setup_fee_db_total=setup_fee_db_total,
        setup_fee_txns_count=setup_fee_txns_count,
        setup_fee_txns_total=setup_fee_txns_total,
        setup_fee_discrepancy=setup_fee_db_total - setup_fee_txns_total,
        suspicious_items=suspicious,
        mutual_ref_mismatch_count=mutual_ref_mismatch_count,
    )


async def svc_get_ceremony_revenue(
    db: AsyncSession,
    *,
    from_date: date,
    to_date: date,
    q: str = "",
) -> CeremonyRevenueOut:
    """Aeino's revenue for the period, one row per ceremony.

    The dashboard's tiles answer «how much did we earn»; this answers «off
    which ceremonies». It therefore has to reconcile with them exactly, so both
    aggregates repeat the predicates ``svc_get_revenue_summary`` uses —
    ``verified`` setup-fee transactions on ``verified_at``, ``paid`` gifts on
    ``paid_at`` (ADR 0030).

    Refunded gifts are counted separately rather than netted off. The tiles
    exclude them, so folding them into the commission column would make the
    table disagree with the number above it — but an admin still needs to see
    that a ceremony's revenue was reversed, hence its own pair of columns.

    Returns every ceremony with revenue in the period (capped, highest revenue
    first) — the page filters, sorts and exports client-side, which only works
    if it holds the whole period.
    """
    from operations.auth.models import User
    from operations.ceremony.models import CeremonyType
    from operations.ceremony.naming import ceremony_display_name_expr
    from settings import settings

    from_dt, to_dt = _period_bounds(from_date, to_date)

    # ── setup fees, per ceremony ─────────────────────────────────────────────
    setup_agg = (
        select(
            PaymentTransaction.ceremony_id.label("ceremony_id"),
            func.coalesce(func.sum(PaymentTransaction.amount), 0).label("setup_fee_amount"),
            func.max(_TXN_VERIFIED_AT).label("last_setup_at"),
        )
        .where(
            PaymentTransaction.purpose == PAYMENT_PURPOSE_CEREMONY_SETUP,
            PaymentTransaction.status == "verified",
            _TXN_VERIFIED_AT >= from_dt,
            _TXN_VERIFIED_AT <= to_dt,
            PaymentTransaction.ceremony_id.is_not(None),
        )
        .group_by(PaymentTransaction.ceremony_id)
        .subquery()
    )

    # ── invitation fees, per ceremony ────────────────────────────────────────
    # Its own subquery rather than a `purpose IN (…)` on `setup_agg`: the table
    # gives each fee its own column, and one aggregate over both purposes could
    # only ever produce their sum.
    invitation_agg = (
        select(
            PaymentTransaction.ceremony_id.label("ceremony_id"),
            func.coalesce(func.sum(PaymentTransaction.amount), 0).label("invitation_fee_amount"),
            func.count(PaymentTransaction.id).label("invitation_order_count"),
            func.max(_TXN_VERIFIED_AT).label("last_invitation_at"),
        )
        .where(
            PaymentTransaction.purpose == PAYMENT_PURPOSE_INVITATION,
            PaymentTransaction.status == "verified",
            _TXN_VERIFIED_AT >= from_dt,
            _TXN_VERIFIED_AT <= to_dt,
            PaymentTransaction.ceremony_id.is_not(None),
        )
        .group_by(PaymentTransaction.ceremony_id)
        .subquery()
    )

    # ── gift commissions, per ceremony ───────────────────────────────────────
    # `paid` and `refunded` are aggregated in one pass with FILTER clauses: a
    # ceremony whose only activity in the period was a refund still needs a row,
    # and two separate subqueries would make that a third outer join.
    # Host-recorded cash gifts are not revenue-bearing money; they stay out.
    paid_only = gift_is_gateway_paid()
    refunded_only = Gift.status == "refunded"
    gift_agg = (
        select(
            Gift.ceremony_id.label("ceremony_id"),
            func.count(Gift.id).filter(paid_only).label("paid_gift_count"),
            func.coalesce(func.sum(Gift.amount).filter(paid_only), 0).label("gift_amount_total"),
            func.coalesce(func.sum(Gift.commission_amount).filter(paid_only), 0).label(
                "gift_commission_amount"
            ),
            func.count(Gift.id).filter(refunded_only).label("refunded_gift_count"),
            func.coalesce(func.sum(Gift.commission_amount).filter(refunded_only), 0).label(
                "refunded_commission_amount"
            ),
            func.max(_GIFT_PAID_AT).filter(paid_only).label("last_gift_at"),
        )
        .where(
            Gift.status.in_(("paid", "refunded")),
            gift_is_gateway_backed(),
            # A refunded gift keeps the `paid_at` of the payment it reverses,
            # so it lands in the period whose revenue it actually affected.
            _GIFT_PAID_AT >= from_dt,
            _GIFT_PAID_AT <= to_dt,
        )
        .group_by(Gift.ceremony_id)
        .subquery()
    )

    setup_fee_col = func.coalesce(setup_agg.c.setup_fee_amount, 0)
    commission_col = func.coalesce(gift_agg.c.gift_commission_amount, 0)
    invitation_fee_col = func.coalesce(invitation_agg.c.invitation_fee_amount, 0)
    total_revenue_col = setup_fee_col + commission_col + invitation_fee_col

    stmt = (
        select(
            Ceremony.id.label("ceremony_id"),
            ceremony_display_name_expr().label("ceremony_title"),
            Ceremony.short_code.label("ceremony_short_code"),
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
            User.full_name.label("host_name"),
            User.phone.label("host_phone"),
            Ceremony.event_date,
            Ceremony.status,
            func.coalesce(gift_agg.c.paid_gift_count, 0).label("paid_gift_count"),
            func.coalesce(gift_agg.c.gift_amount_total, 0).label("gift_amount_total"),
            setup_fee_col.label("setup_fee_amount"),
            commission_col.label("gift_commission_amount"),
            invitation_fee_col.label("invitation_fee_amount"),
            func.coalesce(invitation_agg.c.invitation_order_count, 0).label(
                "invitation_order_count"
            ),
            total_revenue_col.label("total_revenue"),
            func.coalesce(gift_agg.c.refunded_gift_count, 0).label("refunded_gift_count"),
            func.coalesce(gift_agg.c.refunded_commission_amount, 0).label(
                "refunded_commission_amount"
            ),
            # Postgres GREATEST ignores NULL operands unless every one is NULL,
            # so a ceremony with only a setup fee (or only gifts) still gets its
            # own timestamp rather than NULL.
            func.greatest(
                setup_agg.c.last_setup_at,
                gift_agg.c.last_gift_at,
                invitation_agg.c.last_invitation_at,
            ).label("last_revenue_at"),
        )
        .select_from(Ceremony)
        .outerjoin(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .outerjoin(User, Ceremony.host_user_id == User.id)
        .outerjoin(setup_agg, setup_agg.c.ceremony_id == Ceremony.id)
        .outerjoin(gift_agg, gift_agg.c.ceremony_id == Ceremony.id)
        .outerjoin(invitation_agg, invitation_agg.c.ceremony_id == Ceremony.id)
        # Driving off Ceremony keeps the joins simple, so this is what restricts
        # the result to the period: a ceremony with no setup fee, no gift and no
        # invitation order in the window contributed nothing and does not belong
        # in a revenue table.
        .where(
            (setup_agg.c.ceremony_id.is_not(None))
            | (gift_agg.c.ceremony_id.is_not(None))
            | (invitation_agg.c.ceremony_id.is_not(None)),
        )
    )

    if q:
        # Same fields the ceremony-management table searches, so an admin who
        # found a ceremony there can find it here by typing the same thing.
        stmt = stmt.where(
            or_(
                ceremony_display_name_expr().ilike(f"%{q}%"),
                Ceremony.short_code.ilike(f"%{q}%"),
                User.full_name.ilike(f"%{q}%"),
                User.phone.ilike(f"%{q}%"),
            )
        )

    counted = stmt.subquery()
    total = int((await db.execute(select(func.count()).select_from(counted))).scalar_one())

    row_cap = settings.admin_finance_ceremony_rows_max
    rows = (
        (
            await db.execute(
                stmt.order_by(total_revenue_col.desc(), Ceremony.id.desc()).limit(row_cap)
            )
        )
        .mappings()
        .all()
    )

    # Grand totals come from the summary's own queries, not from summing the
    # rows: they are what the tiles show, and the gap between the two is the
    # number an admin needs when the table does not add up (see
    # `unattributed_revenue`).
    summary = await svc_get_revenue_summary(db, from_date, to_date)
    setup_fee_total = int(summary["setup_fee_total"])
    gift_commission_total = int(summary["gift_commission_total"])
    invitation_fee_total = int(summary["invitation_fee_total"])
    period_total = setup_fee_total + gift_commission_total + invitation_fee_total

    # Attribution gap is measured against *all* matching ceremonies, so a
    # truncated page or a search filter never looks like missing money.
    attributed = int(
        (
            await db.execute(
                select(
                    func.coalesce(func.sum(setup_agg.c.setup_fee_amount), 0)
                    + func.coalesce(func.sum(gift_agg.c.gift_commission_amount), 0)
                    + func.coalesce(func.sum(invitation_agg.c.invitation_fee_amount), 0)
                )
                .select_from(Ceremony)
                .outerjoin(setup_agg, setup_agg.c.ceremony_id == Ceremony.id)
                .outerjoin(gift_agg, gift_agg.c.ceremony_id == Ceremony.id)
                .outerjoin(invitation_agg, invitation_agg.c.ceremony_id == Ceremony.id)
            )
        ).scalar_one()
        or 0
    )

    items = [
        CeremonyRevenueItem(
            **dict(r),
            avg_gift_amount=(
                int(r["gift_amount_total"] // r["paid_gift_count"]) if r["paid_gift_count"] else 0
            ),
            effective_commission_rate=(
                round(r["gift_commission_amount"] * 100 / r["gift_amount_total"], 2)
                if r["gift_amount_total"]
                else None
            ),
            revenue_share_pct=(
                round(r["total_revenue"] * 100 / period_total, 2) if period_total else 0.0
            ),
        )
        for r in rows
    ]

    return CeremonyRevenueOut(
        from_date=str(from_date),
        to_date=str(to_date),
        items=items,
        total=total,
        setup_fee_total=setup_fee_total,
        gift_commission_total=gift_commission_total,
        invitation_fee_total=invitation_fee_total,
        total_revenue=period_total,
        unattributed_revenue=max(period_total - attributed, 0),
        truncated=total > row_cap,
    )


async def svc_get_revenue_breakdown(
    db: AsyncSession,
    *,
    kind: BreakdownKind,
    from_date: date,
    to_date: date,
    page: int,
    page_size: int,
) -> RevenueBreakdownOut:
    """The individual payments behind one revenue tile.

    Every branch reuses ``_period_bounds`` and repeats the *same* status and
    timestamp predicates ``svc_get_revenue_summary`` aggregates on — since
    ADR 0030 that means ``verified_at`` for a fee transaction and ``paid_at``
    for a gift. A drill-down that filtered on a different column than its tile
    would list rows adding up to a different number than the one that was
    clicked.

    ``occurred_at`` is that same filtered timestamp, so the list can never print
    a date outside the range it was asked for.
    """
    from operations.auth.models import User
    from operations.ceremony.models import CeremonyType
    from operations.ceremony.naming import ceremony_display_name_expr

    from_dt, to_dt = _period_bounds(from_date, to_date)
    offset = (page - 1) * page_size

    # Both host-paid fees are the same query with one predicate swapped, so they
    # share a branch: a copy of it per fee is how the two drift apart, and this
    # is the code that has to agree with its tile to the rial.
    fee_purpose = {
        BREAKDOWN_SETUP_FEE: PAYMENT_PURPOSE_CEREMONY_SETUP,
        BREAKDOWN_INVITATION_FEE: PAYMENT_PURPOSE_INVITATION,
    }.get(kind)

    if fee_purpose is not None:
        # The host pays both fees, so the host *is* the counterparty.
        where_clause = (
            PaymentTransaction.purpose == fee_purpose,
            PaymentTransaction.status == "verified",
            _TXN_VERIFIED_AT >= from_dt,
            _TXN_VERIFIED_AT <= to_dt,
        )
        base = (
            select(
                PaymentTransaction.id.label("id"),
                Ceremony.id.label("ceremony_id"),
                ceremony_display_name_expr().label("ceremony_title"),
                Ceremony.short_code.label("ceremony_short_code"),
                User.full_name.label("host_name"),
                User.full_name.label("payer_name"),
                PaymentTransaction.amount.label("amount"),
                _TXN_VERIFIED_AT.label("occurred_at"),
            )
            .select_from(PaymentTransaction)
            .outerjoin(Ceremony, PaymentTransaction.ceremony_id == Ceremony.id)
            .outerjoin(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
            .outerjoin(User, Ceremony.host_user_id == User.id)
            .where(*where_clause)
        )
        totals = (
            await db.execute(
                select(
                    func.count(PaymentTransaction.id),
                    func.coalesce(func.sum(PaymentTransaction.amount), 0),
                ).where(*where_clause)
            )
        ).one()
        order_col = _TXN_VERIFIED_AT
    else:
        payer = aliased(User)
        base = (
            select(
                Gift.id.label("id"),
                Ceremony.id.label("ceremony_id"),
                ceremony_display_name_expr().label("ceremony_title"),
                Ceremony.short_code.label("ceremony_short_code"),
                User.full_name.label("host_name"),
                payer.full_name.label("payer_name"),
                Gift.commission_amount.label("amount"),
                _GIFT_PAID_AT.label("occurred_at"),
            )
            .select_from(Gift)
            .outerjoin(Ceremony, Gift.ceremony_id == Ceremony.id)
            .outerjoin(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
            .outerjoin(User, Ceremony.host_user_id == User.id)
            .outerjoin(payer, Gift.payer_user_id == payer.id)
            .where(
                gift_is_gateway_paid(),
                _GIFT_PAID_AT >= from_dt,
                _GIFT_PAID_AT <= to_dt,
            )
        )
        totals = (
            await db.execute(
                select(
                    func.count(Gift.id),
                    func.coalesce(func.sum(Gift.commission_amount), 0),
                ).where(
                    gift_is_gateway_paid(),
                    _GIFT_PAID_AT >= from_dt,
                    _GIFT_PAID_AT <= to_dt,
                )
            )
        ).one()
        order_col = _GIFT_PAID_AT

    rows = (
        (await db.execute(base.order_by(order_col.desc()).offset(offset).limit(page_size)))
        .mappings()
        .all()
    )

    return RevenueBreakdownOut(
        kind=kind,
        from_date=str(from_date),
        to_date=str(to_date),
        items=[RevenueBreakdownItem(**dict(r)) for r in rows],
        total=int(totals[0] or 0),
        total_amount=int(totals[1] or 0),
        page=page,
        page_size=page_size,
    )
