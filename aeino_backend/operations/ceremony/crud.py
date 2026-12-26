"""Database access layer for the ceremony module."""

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import CEREMONY_STATUS_EXPIRED, Ceremony, CeremonyType, CeremonyTypeRole
from .naming import ceremony_display_name_expr


async def crud_list_ceremony_types(db: AsyncSession):
    stmt = (
        select(CeremonyType.id, CeremonyType.code, CeremonyType.name_fa)
        .where(CeremonyType.is_active.is_(True))
        .order_by(CeremonyType.id)
        .limit(200)
    )
    result = await db.execute(stmt)
    return result.mappings().all()


async def crud_get_ceremony_type_config(db: AsyncSession, code: str):
    """Return the active type row (id + rule columns) for a code, or None."""
    stmt = select(
        CeremonyType.id,
        CeremonyType.code,
        CeremonyType.name_fa,
        CeremonyType.date_rule,
        CeremonyType.date_past_window_days,
        CeremonyType.duplicate_rule,
        CeremonyType.duplicate_cap,
    ).where(CeremonyType.code == code, CeremonyType.is_active.is_(True))
    return (await db.execute(stmt)).mappings().first()


async def crud_get_ceremony_type_date_rule(db: AsyncSession, ceremony_type_id: int):
    """Date-rule columns of a ceremony's own type, active or not.

    Read by id rather than through the active-only config lookup: a ceremony
    keeps the rule it was registered under even if its type is later retired.
    """
    stmt = select(CeremonyType.date_rule, CeremonyType.date_past_window_days).where(
        CeremonyType.id == ceremony_type_id
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_list_type_roles(db: AsyncSession, ceremony_type_id: int):
    stmt = (
        select(
            CeremonyTypeRole.key,
            CeremonyTypeRole.label_fa,
            CeremonyTypeRole.needs_national_id,
            CeremonyTypeRole.is_required,
            CeremonyTypeRole.sort_order,
        )
        .where(CeremonyTypeRole.ceremony_type_id == ceremony_type_id)
        .order_by(CeremonyTypeRole.sort_order)
    )
    return (await db.execute(stmt)).mappings().all()


async def crud_list_ceremonies(
    db: AsyncSession,
    host_user_id: int,
    page: int,
    page_size: int,
) -> tuple[list, int]:
    from operations.gift.models import Gift  # local import — avoids circular dep at module load

    gift_count_sub = (
        select(func.count(Gift.id))
        .where(Gift.ceremony_id == Ceremony.id)
        .where(Gift.status == "paid")
        .correlate(Ceremony)
        .scalar_subquery()
        .label("gift_count")
    )
    total_amount_sub = (
        select(func.coalesce(func.sum(Gift.amount), 0))
        .where(Gift.ceremony_id == Ceremony.id)
        .where(Gift.status == "paid")
        .correlate(Ceremony)
        .scalar_subquery()
        .label("total_gifts_amount")
    )
    base_filter = Ceremony.host_user_id == host_user_id
    total = int((await db.execute(select(func.count(Ceremony.id)).where(base_filter))).scalar_one())

    # An `expired` ceremony is a registration the host abandoned: the setup fee
    # was never paid, so no gift was ever received, and the completion deadline
    # has since passed (scheduler/jobs/expire_pending_ceremonies flips it). It
    # is dead weight in the host's list, so it sinks below every live ceremony
    # rather than competing for the top slot on event_date alone.
    #
    # Ranked here in SQL, not in the client, because the list is paginated:
    # re-sorting one fetched page would only push expired rows to the bottom of
    # *that* page, and an expired ceremony with a recent date would still open
    # the list. `id` is the tiebreaker so rows sharing an event_date keep a
    # stable order across pages instead of being shuffled by the planner.
    inactive_rank = case((Ceremony.status == CEREMONY_STATUS_EXPIRED, 1), else_=0)

    stmt = (
        select(
            Ceremony.id,
            ceremony_display_name_expr().label("display_name"),
            Ceremony.slug,
            Ceremony.short_code,
            Ceremony.event_date,
            Ceremony.status,
            Ceremony.gifts_close_at,
            CeremonyType.code.label("ceremony_type_code"),
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
            gift_count_sub,
            total_amount_sub,
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .where(base_filter)
        .order_by(inactive_rank, Ceremony.event_date.desc(), Ceremony.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    result = await db.execute(stmt)
    return list(result.mappings().all()), total


async def crud_get_ceremony(db: AsyncSession, ceremony_id: int, host_user_id: int):
    stmt = (
        select(
            Ceremony.id,
            ceremony_display_name_expr().label("display_name"),
            Ceremony.host_name,
            Ceremony.slug,
            Ceremony.short_code,
            Ceremony.event_date,
            Ceremony.event_time,
            # Structured venue (ADR 0020) — svc_get_ceremony resolves these into
            # the location/lat/lng the host detail page and mobile app read.
            Ceremony.event_province,
            Ceremony.event_city,
            Ceremony.event_venue_name,
            Ceremony.event_venue_location,
            Ceremony.status,
            Ceremony.first_gift_paid_at,
            Ceremony.gifts_close_at,
            Ceremony.closed_at,
            Ceremony.closed_reason,
            Ceremony.is_public,
            Ceremony.gift_target_amount,
            Ceremony.ceremony_type_id,
            Ceremony.host_user_id,
            Ceremony.created_at,
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_contract_context_row(db: AsyncSession, ceremony_id: int, host_user_id: int):
    """Every column the hosting contract's parameters resolve from, in one read.

    Joins the host's User row because half the contract is about the party
    signing it (name, national ID, phone, date of birth), and CeremonyType for
    the ceremony's Persian type name. Host-scoped like ``crud_get_ceremony`` —
    a host can only render the contract for their own ceremony.
    """
    from operations.auth.models import User

    stmt = (
        select(
            ceremony_display_name_expr().label("display_name"),
            Ceremony.event_date,
            Ceremony.event_time,
            Ceremony.event_province,
            Ceremony.event_city,
            Ceremony.event_venue_name,
            Ceremony.short_code,
            Ceremony.setup_fee_amount,
            Ceremony.beneficiary_primary_name,
            Ceremony.beneficiary_primary_national_id,
            Ceremony.beneficiary_secondary_name,
            Ceremony.beneficiary_secondary_national_id,
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
            User.full_name.label("host_full_name"),
            User.national_id.label("host_national_id"),
            User.phone.label("host_phone"),
            User.birth_date.label("host_birth_date"),
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .join(User, Ceremony.host_user_id == User.id)
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_get_ceremony_legal_snapshot(db: AsyncSession, ceremony_id: int, host_user_id: int):
    """Return one host-owned ceremony's frozen legal-terms snapshot columns
    (ADR 0026), or None when the ceremony does not exist / isn't the caller's.

    Host-scoped on ``host_user_id`` exactly like ``crud_get_ceremony`` so a host
    can only read the agreement they accepted for their own ceremony.
    """
    stmt = (
        select(
            Ceremony.id,
            Ceremony.legal_terms_document_id,
            Ceremony.legal_terms_version,
            Ceremony.legal_terms_content_hash,
            Ceremony.legal_terms_accepted_at,
            Ceremony.legal_terms_rendered_html,
            Ceremony.legal_terms_rendered_hash,
        )
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_get_ceremony_draft(db: AsyncSession, ceremony_id: int, host_user_id: int):
    """Every column the registration wizard needs to resume an unfinished draft.

    Host-scoped like ``crud_get_ceremony``. Status is returned rather than
    filtered on so the service can tell «not yours / gone» (404) apart from
    «already published» (409) instead of collapsing both into not-found.
    """
    stmt = (
        select(
            Ceremony.id,
            Ceremony.status,
            Ceremony.setup_fee_amount,
            Ceremony.event_date,
            Ceremony.event_time,
            Ceremony.event_province,
            Ceremony.event_city,
            Ceremony.event_venue_name,
            Ceremony.event_venue_location,
            Ceremony.beneficiary_primary_name,
            Ceremony.beneficiary_primary_national_id,
            Ceremony.beneficiary_secondary_name,
            Ceremony.beneficiary_secondary_national_id,
            Ceremony.legal_terms_accepted_at,
            CeremonyType.code.label("ceremony_type_code"),
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_get_ceremony_by_short_code(db: AsyncSession, short_code: str):
    # Public lookup — only `published` + `is_public=True` rows whose host is
    # NOT suspended are visible. Pending/expired/archived ceremonies, and
    # ceremonies of a suspended host, must look identical to "not found" so a
    # guest cannot probe registration state (or host suspension) via the
    # short_code — and cannot contribute to a frozen ceremony.
    from operations.auth.models import User

    stmt = (
        select(
            Ceremony.id,
            ceremony_display_name_expr().label("display_name"),
            # Host display name + start time feed the guest confirmation screen
            # («میزبان» / «زمان … مورخ …») — both may be NULL on legacy rows.
            Ceremony.host_name,
            Ceremony.short_code,
            Ceremony.event_date,
            Ceremony.event_time,
            # Structured venue fields (ADR 0020) — svc_get_ceremony_public
            # resolves these into the location/lat/lng the guest page reads.
            Ceremony.event_province,
            Ceremony.event_city,
            Ceremony.event_venue_name,
            Ceremony.event_venue_location,
            Ceremony.status,
            Ceremony.gifts_close_at,
            Ceremony.is_public,
            Ceremony.gift_target_amount,
            Ceremony.ceremony_type_id,
            Ceremony.beneficiary_primary_name,
            Ceremony.beneficiary_secondary_name,
            CeremonyType.name_fa.label("ceremony_type_name_fa"),
            CeremonyType.code.label("ceremony_type_code"),
        )
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .join(User, Ceremony.host_user_id == User.id)
        .where(Ceremony.short_code == short_code.upper())
        .where(Ceremony.status == "published")
        .where(Ceremony.is_public.is_(True))
        .where(User.suspended_at.is_(None))
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_get_ceremony_stats(db: AsyncSession, ceremony_id: int, host_user_id: int):
    """Return paid-gift totals for one ceremony. Returns None if ownership fails."""
    # Ownership check — avoids leaking stats for another user's ceremony.
    owns = await db.scalar(
        select(Ceremony.id)
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
    )
    if owns is None:
        return None

    from operations.gift.models import Gift  # local import to avoid circular dep at module load

    stmt = (
        select(
            func.coalesce(func.sum(Gift.amount), 0).label("total_amount_rial"),
            func.count(Gift.id).label("gift_count"),
        )
        .where(Gift.ceremony_id == ceremony_id)
        .where(Gift.status == "paid")
    )
    result = await db.execute(stmt)
    return result.mappings().first()


async def crud_create_ceremony(db: AsyncSession, data: dict) -> int:
    obj = Ceremony(**data)
    db.add(obj)
    await db.flush()
    return obj.id


async def crud_update_ceremony(
    db: AsyncSession, ceremony_id: int, host_user_id: int, data: dict
) -> None:
    if not data:
        return
    await db.execute(
        update(Ceremony)
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.host_user_id == host_user_id)
        .values(**data)
    )
