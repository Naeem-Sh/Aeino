"""Business logic for the ceremony module.

Creation flow lives in :mod:`.registration_v2` (the three-step wizard per
ADR 0020). This module only handles read + post-publish update.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_get_ceremony,
    crud_get_ceremony_by_short_code,
    crud_get_ceremony_legal_snapshot,
    crud_get_ceremony_stats,
    crud_get_ceremony_type_config,
    crud_get_ceremony_type_date_rule,
    crud_get_contract_context_row,
    crud_list_ceremonies,
    crud_list_ceremony_types,
    crud_list_type_roles,
    crud_update_ceremony,
)
from .models import (
    CEREMONY_CLOSED_REASON_HOST,
    CEREMONY_STATUS_CLOSED,
    CEREMONY_STATUS_EXPIRED,
    CEREMONY_STATUS_PENDING_PAYMENT,
)
from .registration_v2 import enforce_event_date_rule
from .schema import (
    AgreementAcceptedOut,
    CeremonyListItem,
    CeremonyListPageOut,
    CeremonyOut,
    CeremonyPersonaOut,
    CeremonyPublicOut,
    CeremonyStatsOut,
    CeremonyTypeConfigOut,
    CeremonyTypeOut,
    CeremonyTypeRoleOut,
    CeremonyUpdate,
    ContractParameterOut,
    ContractProblemOut,
    LegalTermsOut,
)


async def svc_list_ceremony_types(db: AsyncSession) -> list[CeremonyTypeOut]:
    rows = await crud_list_ceremony_types(db)
    return [CeremonyTypeOut(**row) for row in rows]


async def svc_get_ceremony_type_config(db: AsyncSession, code: str) -> CeremonyTypeConfigOut:
    """Return an active type's roles + rule config — drives the wizard's
    dynamic principal-character inputs (ADR 0025)."""
    type_row = await crud_get_ceremony_type_config(db, code)
    if type_row is None:
        raise app_error(404, ErrorCode.CEREMONY_TYPE_NOT_FOUND)
    role_rows = await crud_list_type_roles(db, int(type_row["id"]))
    return CeremonyTypeConfigOut(
        **type_row,
        roles=[CeremonyTypeRoleOut(**r) for r in role_rows],
    )


async def svc_list_ceremonies(
    db: AsyncSession, user_id: int, page: int, page_size: int
) -> CeremonyListPageOut:
    rows, total = await crud_list_ceremonies(db, user_id, page, page_size)
    return CeremonyListPageOut(
        items=[CeremonyListItem(**row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def svc_get_ceremony(db: AsyncSession, ceremony_id: int, user_id: int) -> CeremonyOut:
    row = await crud_get_ceremony(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    # Resolve the structured v2 venue columns into display fields exactly as
    # the public view does (`_resolve_public_location`), or the host's own
    # detail page — and the mobile app that reads the same fields — show no
    # map for their venue while the guest does.
    return _ceremony_out(row)


async def svc_build_contract(
    db: AsyncSession,
    *,
    ceremony_id: int,
    user_id: int,
    signed_at: datetime,
) -> tuple[dict[str, Any], str, list[dict[str, str]], list[dict[str, str]]]:
    """Render one ceremony's contract and check its parameters.

    Returns ``(agreement_row, rendered_html, parameters, problems)``.

    The single place a contract is rendered. Step 3's preview and the acceptance
    snapshot both call it, differing only in the ``signed_at`` they pass — the
    preview passes "now" so the host sees the timestamp their signature will
    carry, and acceptance passes the moment it is about to persist. Sharing the
    path is what guarantees the text the host read is the text that gets hashed.
    """
    from operations.legal.rendering import (
        build_contract_context,
        render_contract_html,
        validate_contract_context,
    )
    from operations.legal.service import svc_get_active_agreement

    agreement = await svc_get_active_agreement(db)
    row = await crud_get_contract_context_row(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    version = f"v{int(agreement['version_number'])}"
    template_html = str(agreement["content_html"])

    ctx = build_contract_context(
        ceremony=dict(row),
        host={
            "full_name": row["host_full_name"],
            "national_id": row["host_national_id"],
            "phone": row["host_phone"],
            "birth_date": row["host_birth_date"],
        },
        ceremony_type_name=str(row["ceremony_type_name_fa"] or ""),
        agreement_version=version,
        signed_at=signed_at,
    )
    problems = validate_contract_context(
        template_html,
        ctx,
        raw_host_national_id=row["host_national_id"],
        raw_beneficiary_primary_national_id=row["beneficiary_primary_national_id"],
        raw_beneficiary_secondary_national_id=row["beneficiary_secondary_national_id"],
        raw_host_phone=row["host_phone"],
    )
    parameters = _contract_parameters_for_review(template_html, ctx)
    return dict(agreement), render_contract_html(template_html, ctx), parameters, problems


def _contract_parameters_for_review(
    template_html: str, ctx: dict[str, str]
) -> list[dict[str, str]]:
    """The parameters this contract uses, in catalogue order, for the host to check.

    Only what the contract actually references: listing every catalogued token
    would show a host fields their own agreement never mentions, which turns a
    "check your details" block into noise they learn to skip.
    """
    from operations.legal.placeholders import PLACEHOLDERS
    from operations.legal.rendering import used_placeholders

    used = used_placeholders(template_html)
    return [
        {
            "placeholder": p.name,
            "group": p.group,
            "label": p.label,
            "value": ctx.get(p.name, ""),
        }
        for p in PLACEHOLDERS
        if p.name in used
    ]


async def svc_get_active_legal_terms(
    db: AsyncSession, ceremony_id: int | None = None, user_id: int | None = None
) -> LegalTermsOut:
    """Serve the hosting agreement for the step-3 viewer (ADR 0026).

    Reads the immutable published row from ``agreement_documents`` instead of the
    old editable ``SYSTEM_SETTING.legal.text_*`` value. Raises 404
    ``AGREEMENT_NOT_FOUND`` when no version is published yet (the v1 seed in
    migrate.py guarantees one in any provisioned environment).

    With a ``ceremony_id`` the host reads their *own* contract — parameters
    resolved, plus the review list and any problems they still need to fix.
    Without one the bare template is returned, which is all a caller with no
    ceremony in hand (an admin preview) can be given.
    """
    from operations.legal.service import svc_get_active_agreement

    if ceremony_id is None or user_id is None:
        row = await svc_get_active_agreement(db)
        return LegalTermsOut(
            document_id=int(row["id"]),
            version=f"v{int(row['version_number'])}",
            title=row["title"],
            content_html=str(row["content_html"]),
            content_hash=str(row["content_hash"]),
        )

    agreement, rendered_html, parameters, problems = await svc_build_contract(
        db,
        ceremony_id=ceremony_id,
        user_id=user_id,
        signed_at=datetime.now(UTC),
    )
    return LegalTermsOut(
        document_id=int(agreement["id"]),
        version=f"v{int(agreement['version_number'])}",
        title=agreement["title"],
        content_html=rendered_html,
        # The hash still anchors the template version being served. The rendered
        # copy is only hashed once it is signed — a preview is not a contract.
        content_hash=str(agreement["content_hash"]),
        parameters=[ContractParameterOut(**p) for p in parameters],
        problems=[ContractProblemOut(**p) for p in problems],
    )


async def svc_get_accepted_agreement(
    db: AsyncSession, ceremony_id: int, user_id: int
) -> AgreementAcceptedOut:
    """Return the frozen agreement version the host accepted for their ceremony.

    Resolves the snapshot via the ceremony's ``legal_terms_document_id`` FK, so
    the returned text is always the version accepted at registration — publishing
    a newer agreement never changes it (ADR 0026). When the ceremony has no
    recorded acceptance, returns ``accepted=False`` with null detail fields.
    """
    from operations.legal.crud import crud_get_agreement_by_id

    snapshot = await crud_get_ceremony_legal_snapshot(db, ceremony_id, user_id)
    if snapshot is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    document_id = snapshot["legal_terms_document_id"]
    if document_id is None:
        return AgreementAcceptedOut(ceremony_id=ceremony_id, accepted=False)

    doc = await crud_get_agreement_by_id(db, int(document_id))
    if doc is None:
        # FK is ondelete=RESTRICT, so a referenced row cannot vanish; treat a
        # missing one as data corruption rather than a normal "not accepted".
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND)

    # Serve the copy the host actually signed — parameters resolved to this
    # ceremony's date, venue and parties. Rows accepted before contract
    # parameters existed have no rendered snapshot, so they fall back to the
    # template, which is exactly what those hosts saw at the time.
    rendered_html = snapshot["legal_terms_rendered_html"]
    personalized = rendered_html is not None
    return AgreementAcceptedOut(
        ceremony_id=ceremony_id,
        accepted=True,
        document_id=int(document_id),
        version=snapshot["legal_terms_version"],
        version_number=int(doc["version_number"]),
        title=doc["title"],
        content_html=str(rendered_html) if personalized else str(doc["content_html"]),
        # The integrity anchor is the hash of whichever text is being served:
        # the rendered copy's own hash when there is one, else the acceptance-
        # time template hash, else (legacy) the document's.
        content_hash=(
            snapshot["legal_terms_rendered_hash"]
            if personalized
            else snapshot["legal_terms_content_hash"] or str(doc["content_hash"])
        ),
        accepted_at=snapshot["legal_terms_accepted_at"],
        personalized=personalized,
    )


_CEREMONY_EDITABLE_STATUSES = frozenset({"published", "closed"})


async def svc_update_ceremony(
    db: AsyncSession, ceremony_id: int, user_id: int, body: CeremonyUpdate
) -> CeremonyOut:
    row = await crud_get_ceremony(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    current_status = str(row["status"])
    if current_status not in _CEREMONY_EDITABLE_STATUSES:
        raise app_error(
            409,
            ErrorCode.VALIDATION,
            reason="update_not_allowed_from_status",
            status=current_status,
        )
    data = body.model_dump(exclude_unset=True)
    if "event_date" in data:
        new_date = data["event_date"]
        if new_date is None:
            # The column is NOT NULL and the wizard always sets it.
            raise app_error(400, ErrorCode.VALIDATION, reason="event_date_required")
        # Only a *moved* date is re-checked: a client echoing the stored date
        # back must not be refused once the original window has passed.
        if new_date != row["event_date"]:
            type_rule = await crud_get_ceremony_type_date_rule(db, int(row["ceremony_type_id"]))
            if type_rule is None:
                # Fail closed: no rule to check against means no change.
                raise app_error(404, ErrorCode.CEREMONY_TYPE_NOT_FOUND)
            await enforce_event_date_rule(
                db,
                date_rule=str(type_rule["date_rule"]),
                date_past_window_days=type_rule["date_past_window_days"],
                event_date=new_date,
            )
    if data:
        await crud_update_ceremony(db, ceremony_id, user_id, data)
    return await svc_get_ceremony(db, ceremony_id, user_id)


async def svc_get_ceremony_stats(
    db: AsyncSession, ceremony_id: int, user_id: int
) -> CeremonyStatsOut:
    """Return paid-gift totals for a host's ceremony.

    Uses a 30-second Redis cache (key: ceremony:stats:{id}). Cache is
    invalidated in the gift module whenever a gift transitions to paid.
    """
    from redis_cache import cache_get, cache_set

    cache_key = f"ceremony:stats:{ceremony_id}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return CeremonyStatsOut(**cached)  # type: ignore[arg-type]

    row = await crud_get_ceremony_stats(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    stats = CeremonyStatsOut(
        total_amount_rial=int(row["total_amount_rial"]),
        gift_count=int(row["gift_count"]),
    )
    await cache_set(cache_key, stats.model_dump(), ttl=30)
    return stats


def _resolve_public_location(
    row: dict[str, object],
) -> tuple[str | None, float | None, float | None]:
    """Build the guest-facing location fields from the structured v2 venue
    columns (``event_province`` / ``event_city`` / ``event_venue_name`` /
    ``event_venue_location``, ADR 0020).
    """
    province = row.get("event_province")
    city = row.get("event_city")
    venue_name = row.get("event_venue_name")
    parts: list[str] = []
    # Province leads the address, but is dropped when it merely repeats the city
    # name (تهران/اصفهان/شیراز, where استان و شهر share a name) so the guest text
    # never reads «استان تهران، شهر تهران».
    if isinstance(province, str) and province and province != city:
        parts.append(f"استان {province}")
    if isinstance(city, str) and city:
        parts.append(f"شهر {city}")
    if isinstance(venue_name, str) and venue_name:
        parts.append(venue_name)
    location = "، ".join(parts) if parts else None

    coords = row.get("event_venue_location")
    if isinstance(coords, dict):
        lat, lng = coords.get("lat"), coords.get("lng")
        if isinstance(lat, int | float) and isinstance(lng, int | float):
            return location, float(lat), float(lng)

    return location, None, None


def _ceremony_out(row: Mapping[str, Any]) -> CeremonyOut:
    """Build a ``CeremonyOut`` from a raw ``crud_get_ceremony`` row, resolving the
    structured v2 venue columns into the display ``location``/``location_lat``/
    ``location_lng`` fields.

    Those three columns were dropped from the table in v0.1 (ADR 0020) but stay
    required on the schema, resolved from ``event_province``/``event_city``/
    ``event_venue_name``/``event_venue_location``. Every path that returns a
    ceremony to the host must go through here — including the idempotent no-op
    early returns in the lifecycle services below — or ``CeremonyOut(**row)`` 500s
    on the missing fields.
    """
    row_data = dict(row)
    row_data["location"], row_data["location_lat"], row_data["location_lng"] = (
        _resolve_public_location(row_data)
    )
    return CeremonyOut(**row_data)


async def svc_get_public_ceremony(db: AsyncSession, short_code: str) -> CeremonyPublicOut:
    """Public guest-facing ceremony view.

    Cached for ``public_ceremony_cache_ttl_seconds`` (default 60s) under
    ``ceremony:public:{short_code}`` — this is the highest-traffic guest endpoint
    (QR/link opens). No explicit invalidation: the short TTL self-heals a stale
    display, and the money path is gated independently — ``svc_initiate_gift``
    re-reads the ceremony from the DB and rejects it if the status is not
    ``published``, it is ``closed``, or the host is suspended. So a stale view can
    never let a gift through to a frozen/closed/unpublished ceremony; the only
    residual effect is a ≤TTL cosmetic lag on the page itself. Only successful
    lookups are cached (no negative caching — the per-IP rate limiter already
    absorbs enumeration).
    """
    from redis_cache import cache_get, cache_set
    from settings import settings

    ttl = settings.public_ceremony_cache_ttl_seconds
    cache_key = f"ceremony:public:{short_code}"
    if ttl > 0:
        cached = await cache_get(cache_key)
        if isinstance(cached, dict):
            try:
                return CeremonyPublicOut(**cached)
            except Exception:  # noqa: S110 — malformed/stale cache; fall through to DB
                pass

    row = await crud_get_ceremony_by_short_code(db, short_code)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    # Pair the type's role labels with the registered beneficiary names so the
    # public page can show e.g. عروس → سارا (ADR 0025 CR-5). Roles come back
    # ordered by sort_order; index 0 maps to the primary beneficiary slot, 1 to
    # the secondary — the same fixed mapping the registration flow writes.
    role_rows = await crud_list_type_roles(db, int(row["ceremony_type_id"]))
    beneficiary_names = (row["beneficiary_primary_name"], row["beneficiary_secondary_name"])
    personas = [
        CeremonyPersonaOut(label_fa=role["label_fa"], name=beneficiary_names[idx].strip())
        for idx, role in enumerate(role_rows)
        if idx < len(beneficiary_names)
        and beneficiary_names[idx]
        and beneficiary_names[idx].strip()
    ]
    row_data = dict(row)
    row_data["location"], row_data["location_lat"], row_data["location_lng"] = (
        _resolve_public_location(row_data)
    )
    out = CeremonyPublicOut(**row_data, personas=personas)
    if ttl > 0:
        await cache_set(cache_key, out.model_dump(), ttl=ttl)
    return out


# ─────────────── host-side ceremony lifecycle ───────────────


async def svc_archive_ceremony(db: AsyncSession, ceremony_id: int, user_id: int) -> CeremonyOut:
    """Move a ceremony to ``archived`` status.

    Allowed source states: ``published``, ``closed``, ``expired``. Other
    states (``pending_payment``) reject — the host should cancel/expire,
    not archive, those.
    """
    row = await crud_get_ceremony(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    current_status = str(row["status"])
    if current_status == "archived":
        return _ceremony_out(row)
    if current_status not in ("published", "closed", "expired"):
        raise app_error(
            409,
            ErrorCode.VALIDATION,
            reason="archive_not_allowed_from_status",
            status=current_status,
        )
    await crud_update_ceremony(db, ceremony_id, user_id, {"status": "archived"})
    return await svc_get_ceremony(db, ceremony_id, user_id)


async def svc_cancel_pending_ceremony(
    db: AsyncSession, ceremony_id: int, user_id: int
) -> CeremonyOut:
    """Host-initiated abandonment of a registration that never got paid for.

    Only ``pending_payment`` qualifies: no setup fee cleared, so no gift can
    exist and there is nothing to unwind. The row moves to ``expired`` — the
    same state the TTL sweeper produces — rather than being deleted, because
    the record of who registered which national ID has to outlive the host
    changing their mind.

    The point of the transition is that ``expired`` is exempt from the
    duplicate cap: cancelling frees the beneficiary to be registered again
    right away, instead of making the host wait out
    ``ceremony.pending_payment_ttl_hours``. Idempotent — cancelling an already
    cancelled draft is a no-op, not an error.
    """
    row = await crud_get_ceremony(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    current_status = str(row["status"])
    if current_status == CEREMONY_STATUS_EXPIRED:
        return _ceremony_out(row)
    if current_status != CEREMONY_STATUS_PENDING_PAYMENT:
        raise app_error(
            409,
            ErrorCode.CEREMONY_CANCEL_REQUIRES_PENDING,
            status=current_status,
        )
    await crud_update_ceremony(db, ceremony_id, user_id, {"status": CEREMONY_STATUS_EXPIRED})
    return await svc_get_ceremony(db, ceremony_id, user_id)


async def svc_close_ceremony(db: AsyncSession, ceremony_id: int, user_id: int) -> CeremonyOut:
    """Move a ``published`` ceremony to ``closed`` — guests can no longer gift."""
    row = await crud_get_ceremony(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    current_status = str(row["status"])
    if current_status == "closed":
        return _ceremony_out(row)
    if current_status != "published":
        raise app_error(
            409,
            ErrorCode.VALIDATION,
            reason="close_requires_published",
            status=current_status,
        )
    # Record who closed it (ADR 0028). Support needs «the host ended this» to be
    # distinguishable from «the gift window expired» without reading the audit
    # log, and the guest-facing error text differs between the two.
    await crud_update_ceremony(
        db,
        ceremony_id,
        user_id,
        {
            "status": CEREMONY_STATUS_CLOSED,
            "closed_at": datetime.now(UTC),
            "closed_reason": CEREMONY_CLOSED_REASON_HOST,
        },
    )
    return await svc_get_ceremony(db, ceremony_id, user_id)
