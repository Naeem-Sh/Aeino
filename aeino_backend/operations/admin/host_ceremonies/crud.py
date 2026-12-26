"""CRUD layer for admin host-ceremonies management."""

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from operations.admin.identity_suspension.models import IdentitySuspension
from operations.auth.models import User
from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.ceremony_report.crud import OPEN_STATUSES
from operations.ceremony_report.models import CeremonyReport
from operations.gift.models import Gift


def _location_display(row: dict) -> str | None:
    parts = [
        p
        for p in [
            row.get("event_city"),
            row.get("event_province"),
            row.get("event_venue_name"),
        ]
        if p
    ]
    return " — ".join(parts) if parts else None


def _gift_correlated_count(ceremony_alias: type) -> object:
    return (
        select(func.count())
        .select_from(Gift)
        .where(Gift.ceremony_id == ceremony_alias.id, Gift.status == "paid")
        .correlate(ceremony_alias)
        .scalar_subquery()
    )


def _gift_correlated_sum(ceremony_alias: type) -> object:
    return (
        select(func.coalesce(func.sum(Gift.amount), 0))
        .select_from(Gift)
        .where(Gift.ceremony_id == ceremony_alias.id, Gift.status == "paid")
        .correlate(ceremony_alias)
        .scalar_subquery()
    )


def _report_correlated_count(ceremony_alias: type, *, open_only: bool) -> object:
    stmt = (
        select(func.count())
        .select_from(CeremonyReport)
        .where(CeremonyReport.ceremony_id == ceremony_alias.id)
    )
    if open_only:
        stmt = stmt.where(CeremonyReport.status.in_(OPEN_STATUSES))
    return stmt.correlate(ceremony_alias).scalar_subquery()


def _active_suspension_count(ceremony_alias: type) -> object:
    """How many identifiers are currently blocked *because of* this ceremony.

    Scoped to `ceremony_id` rather than to the ceremony's identifiers: the
    column answers "was this row actioned", not "is this host blocked for any
    reason", which is what the host-users page is for.
    """
    return (
        select(func.count())
        .select_from(IdentitySuspension)
        .where(IdentitySuspension.ceremony_id == ceremony_alias.id)
        .where(IdentitySuspension.lifted_at.is_(None))
        .correlate(ceremony_alias)
        .scalar_subquery()
    )


async def crud_get_ceremony_identifiers(db: AsyncSession, ceremony_id: int):
    """The four identifiers the «تعلیق» dialog can act on, plus the host row id."""
    stmt = (
        select(
            Ceremony.id,
            Ceremony.host_user_id,
            User.national_id.label("host_national_id"),
            User.phone.label("host_phone"),
            Ceremony.beneficiary_primary_national_id,
            Ceremony.beneficiary_secondary_national_id,
        )
        .join(User, Ceremony.host_user_id == User.id)
        .where(Ceremony.id == ceremony_id)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_list_ceremonies(
    db: AsyncSession,
    q: str = "",
) -> tuple[list[dict], int]:
    paid_count_sq = _gift_correlated_count(Ceremony)
    paid_total_sq = _gift_correlated_sum(Ceremony)
    open_report_sq = _report_correlated_count(Ceremony, open_only=True)

    data_stmt = (
        select(
            Ceremony.id,
            ceremony_display_name_expr().label("display_name"),
            Ceremony.slug,
            # Surfaced on the list because the suspend dialog uses it as the
            # typed-confirmation token, and the operator has to be able to read
            # it off the row they are about to act on.
            Ceremony.short_code,
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
            Ceremony.event_date,
            Ceremony.event_province,
            Ceremony.event_city,
            Ceremony.event_venue_name,
            User.full_name.label("host_name"),
            User.phone.label("host_phone"),
            Ceremony.status,
            paid_count_sq.label("paid_gift_count"),
            paid_total_sq.label("total_paid_gift_amount"),
            open_report_sq.label("open_report_count"),
            _report_correlated_count(Ceremony, open_only=False).label("report_count"),
            _active_suspension_count(Ceremony).label("active_suspension_count"),
            Ceremony.created_at,
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .join(User, Ceremony.host_user_id == User.id)
        # Reported ceremonies float to the top: the alarm is only useful if the
        # operator does not have to page through a date-sorted list to find it.
        .order_by(open_report_sq.desc(), Ceremony.event_date.desc())
    )

    count_stmt = (
        select(func.count())
        .select_from(Ceremony)
        .join(User, Ceremony.host_user_id == User.id)
        # Joined solely so the search below can match the derived display name;
        # every ceremony has a type, so this cannot drop rows from the count.
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
    )

    if q:
        # Search the name an admin actually sees. It is derived, so matching it
        # means matching the parts it is built from — the ceremony type and the
        # principal characters' names — not one stored string.
        cond = or_(
            ceremony_display_name_expr().ilike(f"%{q}%"),
            Ceremony.beneficiary_primary_name.ilike(f"%{q}%"),
            Ceremony.beneficiary_secondary_name.ilike(f"%{q}%"),
            User.full_name.ilike(f"%{q}%"),
            User.phone.ilike(f"%{q}%"),
        )
        data_stmt = data_stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (await db.execute(data_stmt)).mappings().all()

    result: list[dict] = []
    for r in rows:
        d = dict(r)
        d["location_display"] = _location_display(d)
        result.append(d)

    return result, total


async def crud_list_preview_samples(db: AsyncSession, limit: int) -> list[dict]:
    """Real ceremonies the Content Studio can frame as a live preview.

    Only rows that actually have a ``short_code`` qualify: the parameterised
    public pages (``/ceremony/:code``, ``/gift/new/:code``) are addressed by
    that code, and it stays NULL until the setup fee is verified (ADR 0020), so
    a draft ceremony has no previewable URL at all.

    Ordered so the first row is the one an operator would have picked by hand:
    a live (``published``) ceremony first — a closed one renders the "gifts are
    closed" notice instead of the page being edited — then the most recent.
    """
    status_rank = case((Ceremony.status == "published", 0), else_=1)
    stmt = (
        select(
            Ceremony.short_code,
            ceremony_display_name_expr().label("display_name"),
            CeremonyType.code.label("ceremony_type_code"),
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
            Ceremony.status,
            Ceremony.event_date,
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .where(Ceremony.short_code.is_not(None))
        .order_by(status_rank, Ceremony.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_get_ceremony_detail(
    db: AsyncSession,
    ceremony_id: int,
) -> dict | None:
    paid_count_sq = _gift_correlated_count(Ceremony)
    paid_total_sq = _gift_correlated_sum(Ceremony)

    row = (
        (
            await db.execute(
                select(
                    Ceremony.id,
                    ceremony_display_name_expr().label("display_name"),
                    Ceremony.slug,
                    Ceremony.short_code,
                    CeremonyType.name_fa.label("ceremony_type_name_fa"),
                    Ceremony.event_date,
                    Ceremony.event_province,
                    Ceremony.event_city,
                    Ceremony.event_venue_name,
                    User.full_name.label("host_name"),
                    User.phone.label("host_phone"),
                    Ceremony.status,
                    Ceremony.beneficiary_primary_name,
                    Ceremony.beneficiary_secondary_name,
                    paid_count_sq.label("paid_gift_count"),
                    paid_total_sq.label("total_paid_gift_amount"),
                    _report_correlated_count(Ceremony, open_only=True).label("open_report_count"),
                    _report_correlated_count(Ceremony, open_only=False).label("report_count"),
                    _active_suspension_count(Ceremony).label("active_suspension_count"),
                    Ceremony.created_at,
                    Ceremony.published_at,
                )
                .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
                .join(User, Ceremony.host_user_id == User.id)
                .where(Ceremony.id == ceremony_id)
            )
        )
        .mappings()
        .first()
    )

    if not row:
        return None

    d = dict(row)
    d["location_display"] = _location_display(d)

    gifts = list(
        (
            await db.execute(
                select(
                    Gift.id,
                    Gift.honoree_name,
                    Gift.payer_phone,
                    Gift.amount,
                    Gift.commission_amount,
                    Gift.total_paid,
                    Gift.status,
                    Gift.is_proxy_gift,
                    Gift.paid_at,
                    Gift.created_at,
                )
                .where(Gift.ceremony_id == ceremony_id)
                .order_by(Gift.created_at.desc())
            )
        )
        .mappings()
        .all()
    )

    d["gifts"] = [dict(g) for g in gifts]
    return d
