"""Three-step ceremony registration wizard (ADR 0020).

Service-layer entry points:

* :func:`svc_step1_verify_host_identity` — validates national_id + birth_date,
  enforces uniqueness, and sets the placeholder ``host_identity_verified_at``
  timestamp on the user row.
* :func:`svc_step2_save_ceremony_draft` — creates a ``Ceremony`` row in
  ``pending_payment`` status with beneficiary/location/etc. Slug and
  short_code are intentionally left NULL until step 3 verifies the payment.
* :func:`svc_step3_initiate_setup_payment` — snapshots the legal terms,
  calls the payment gateway, and returns the redirect URL. Bank card
  management is decoupled (ADR 0020 W-1) — settlement reads the host's
  default ``BankCard`` at withdrawal, not anything stored on the ceremony.
* :func:`svc_publish_after_verify` — invoked after the gateway confirms the
  setup-fee payment. Generates slug + short_code, flips the row to
  ``published``, and emits ``ceremony.published``.
* :func:`svc_retry_setup_payment` — re-initiates payment for a ceremony
  stuck in ``pending_payment`` (idempotent on idempotency_key).

Placeholders for external services: per ADR 0020 the three verification
endpoints (NIO host identity, NIO death inquiry, Shaparak SHEBA owner-name
match) are not wired in MVP. The service accepts a boolean toggle on the
respective input and sets the corresponding ``*_verified_at`` timestamp.
When the real APIs land, the toggle is removed and replaced by an inline
call to the adapter — no schema change required.
"""

import logging
import re
import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any, TypedDict

from sqlalchemy import ColumnElement, RowMapping, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.admin.system_setting.crud import crud_get_setting
from operations.auth.models import User
from operations.auth.stepup import require_stepup_otp
from operations.auth.utils import age_in_years, is_valid_iranian_national_id
from operations.bank_card.crud import crud_get_card, crud_set_sheba_owner_verified
from operations.payment.client import PaymentClient

from .constants import (
    SHORT_CODE_ALPHABET,
    SHORT_CODE_BASE_LEN,
    SHORT_CODE_FALLBACK_LEN,
    SLUG_GENERATION_MAX_TRIES,
    SLUG_MAX_LEN,
)
from .crud import crud_get_ceremony_draft, crud_list_type_roles
from .models import (
    CEREMONY_STATUS_ARCHIVED,
    CEREMONY_STATUS_EXPIRED,
    CEREMONY_STATUS_PENDING_PAYMENT,
    CEREMONY_STATUS_PUBLISHED,
    Ceremony,
    CeremonyType,
)
from .naming import ceremony_display_name_expr
from .provinces_cities import canonical_city, canonical_province
from .schema import (
    BeneficiaryIn,
    BeneficiaryOut,
    CeremonyDraftResumeOut,
    CeremonyDraftStep2In,
    CeremonyDraftStep2Out,
    CeremonySetupPaymentRetryOut,
    HostIdentityStep1In,
    HostIdentityStep1Out,
    SetupPaymentStep3In,
    SetupPaymentStep3Out,
    VenueLocation,
)

logger = logging.getLogger(__name__)


# ─────────────── tunables (server-authoritative) ───────────────

_DEFAULT_SETUP_FEE_RIAL = 2_000_000  # 200,000 toman
_DEFAULT_HOST_MIN_AGE_YEARS = 18
_DEFAULT_FUNERAL_PAST_DATE_WINDOW_DAYS = 10


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    try:
        row = await crud_get_setting(db, key)
        if row is None:
            return default
        v = row["value"]
        return int(v) if isinstance(v, int) else int(str(v))
    except Exception as err:
        logger.debug("system_setting %s fallback (%s)", key, err)
        return default


# ─────────────── helpers ───────────────


def _generate_short_code(length: int = SHORT_CODE_BASE_LEN) -> str:
    return "".join(secrets.choice(SHORT_CODE_ALPHABET) for _ in range(length))


def _generate_slug_base(title: str) -> str:
    """ASCII slug fragment from the title. Non-ASCII chars (incl. Persian)
    are stripped — we add a random hex suffix to guarantee uniqueness.
    """
    ascii_part = re.sub(r"[^a-zA-Z0-9\s]", " ", title)
    ascii_part = re.sub(r"\s+", "-", ascii_part.strip()).lower().strip("-")
    if len(ascii_part) < 3:
        ascii_part = "ceremony"
    elif len(ascii_part) > SLUG_MAX_LEN:
        ascii_part = ascii_part[:SLUG_MAX_LEN].rstrip("-")
    return ascii_part


async def _slug_exists(db: AsyncSession, slug: str) -> bool:
    stmt = select(Ceremony.id).where(Ceremony.slug == slug).limit(1)
    return (await db.execute(stmt)).first() is not None


async def _short_code_exists(db: AsyncSession, code: str) -> bool:
    stmt = select(Ceremony.id).where(Ceremony.short_code == code).limit(1)
    return (await db.execute(stmt)).first() is not None


async def _allocate_unique_slug(db: AsyncSession, title: str) -> str:
    base = _generate_slug_base(title)
    for _ in range(SLUG_GENERATION_MAX_TRIES):
        candidate = f"{base}-{secrets.token_hex(3)}"
        if not await _slug_exists(db, candidate):
            return candidate
    # Last-resort: pure-random.
    return f"ceremony-{uuid.uuid4().hex[:12]}"


async def _allocate_unique_short_code(db: AsyncSession) -> str:
    for _ in range(SLUG_GENERATION_MAX_TRIES):
        candidate = _generate_short_code()
        if not await _short_code_exists(db, candidate):
            return candidate
    # Fallback to a longer length on persistent collision.
    for _ in range(SLUG_GENERATION_MAX_TRIES):
        candidate = _generate_short_code(SHORT_CODE_FALLBACK_LEN)
        if not await _short_code_exists(db, candidate):
            return candidate
    # Pathological collision rate — surface loudly.
    raise app_error(500, ErrorCode.INTERNAL, reason="short_code_allocation_failed")


async def _get_ceremony_type_by_code(db: AsyncSession, code: str):
    """Fetch a type row with its full rule config (ADR 0025).

    Returns the row regardless of ``is_active`` so the caller can raise the
    precise CEREMONY_TYPE_INACTIVE error instead of a generic not-found.
    """
    stmt = select(
        CeremonyType.id,
        CeremonyType.code,
        CeremonyType.name_fa,
        CeremonyType.is_active,
        CeremonyType.date_rule,
        CeremonyType.date_past_window_days,
        CeremonyType.duplicate_rule,
        CeremonyType.duplicate_cap,
    ).where(CeremonyType.code == code)
    return (await db.execute(stmt)).mappings().first()


async def _enforce_unique_national_id(db: AsyncSession, national_id: str, user_id: int) -> None:
    stmt = select(User.id).where(User.national_id == national_id).where(User.id != user_id).limit(1)
    if (await db.execute(stmt)).first() is not None:
        raise app_error(409, ErrorCode.NATIONAL_ID_ALREADY_USED)


async def _enforce_national_id_not_suspended(db: AsyncSession, national_id: str) -> None:
    """Block host-identity verification when this national_id is suspended.

    Two independent sources, because they answer different questions:

    * An account carrying this national_id is frozen. Suspension is keyed on the
      User row (phone), so a banned host could otherwise re-register with a
      fresh phone number and host again. The national_id is the durable identity
      anchor: if the person behind it is suspended, no account may use it.
    * The national_id itself is on the admin suspension list — which survives the
      account being deleted, and covers a person who never had an account at all.
    """
    from operations.admin.identity_suspension.service import assert_national_id_not_suspended

    await assert_national_id_not_suspended(db, national_id)

    stmt = (
        select(User.id)
        .where(User.national_id == national_id)
        .where(User.suspended_at.is_not(None))
        .limit(1)
    )
    if (await db.execute(stmt)).first() is not None:
        raise app_error(403, ErrorCode.ACCOUNT_SUSPENDED)


# A ceremony in one of these states never took a rial and never will: `archived`
# was retired by the host, `expired` was abandoned before the setup fee cleared
# (or cancelled outright — see `svc_cancel_pending_ceremony`). Neither is
# evidence that these beneficiaries are already being celebrated, so neither may
# consume the anti-fraud cap. Counting them is what locked a host out of a
# national ID forever after one abandoned wizard run, and it contradicted the
# expiry sweeper's own reason for existing (scheduler/jobs/expire_pending_
# ceremonies: «blocking future CEREMONY_DUPLICATE_* uniqueness checks»).
_CAP_EXEMPT_STATUSES = (CEREMONY_STATUS_ARCHIVED, CEREMONY_STATUS_EXPIRED)


def _cap_scope_conditions(
    type_id: int, exclude_ceremony_id: int | None
) -> list[ColumnElement[bool]]:
    """WHERE terms shared by every duplicate-cap query.

    ``exclude_ceremony_id`` keeps the row the caller is about to *update* out of
    its own cap count — without it, re-submitting step 2 against an existing
    draft would count that draft as a rival ceremony and reject the edit.
    """
    conditions: list[ColumnElement[bool]] = [
        Ceremony.ceremony_type_id == type_id,
        Ceremony.status.not_in(_CAP_EXEMPT_STATUSES),
    ]
    if exclude_ceremony_id is not None:
        conditions.append(Ceremony.id != exclude_ceremony_id)
    return conditions


async def _enforce_ceremony_uniqueness_constraint(
    db: AsyncSession,
    *,
    type_id: int,
    duplicate_rule: str,
    duplicate_cap: int,
    primary_nid: str | None,
    secondary_nid: str | None,
    exclude_ceremony_id: int | None = None,
) -> None:
    """Service-layer anti-fraud cap, driven by the type's config (ADR 0025).

    The *queries* are structurally identical to the legacy wedding/funeral
    branches — only the rule/cap that selects which query runs is now read
    from ``CeremonyType.duplicate_rule`` / ``duplicate_cap`` instead of being
    hardcoded. ``national_id`` is matched as a parametrised value (never a SQL
    identifier), so there is no injection surface.

    * ``pair``   — at most ``duplicate_cap`` ceremonies per unordered nid pair.
    * ``single`` — at most ``duplicate_cap`` ceremonies per primary nid.
    * ``none``   — no cap.
    """
    if duplicate_rule == "none" or duplicate_cap <= 0:
        return

    scope = _cap_scope_conditions(type_id, exclude_ceremony_id)

    if duplicate_rule == "pair":
        # CR-2 guarantees a 'pair' type has exactly two NID-bearing roles, so
        # both nids must be present here. If config drifted, fail closed.
        if not primary_nid or not secondary_nid:
            raise app_error(
                400,
                ErrorCode.CEREMONY_DUPLICATE_LIMIT_REACHED,
                reason="pair_rule_requires_two_national_ids",
            )
        # Unordered pair: count rows where (primary, secondary) is a permutation
        # of the input pair.
        stmt = (
            select(func.count(Ceremony.id))
            .where(*scope)
            .where(
                or_(
                    (Ceremony.beneficiary_primary_national_id == primary_nid)
                    & (Ceremony.beneficiary_secondary_national_id == secondary_nid),
                    (Ceremony.beneficiary_primary_national_id == secondary_nid)
                    & (Ceremony.beneficiary_secondary_national_id == primary_nid),
                )
            )
        )
        count = int((await db.execute(stmt)).scalar_one() or 0)
        if count >= duplicate_cap:
            raise app_error(409, ErrorCode.CEREMONY_DUPLICATE_LIMIT_REACHED, cap=duplicate_cap)
        return

    if duplicate_rule == "single":
        # Nothing to key the cap on if the primary role carries no nid.
        if not primary_nid:
            return
        stmt = (
            select(func.count(Ceremony.id))
            .where(*scope)
            .where(Ceremony.beneficiary_primary_national_id == primary_nid)
        )
        count = int((await db.execute(stmt)).scalar_one() or 0)
        if count >= duplicate_cap:
            raise app_error(409, ErrorCode.CEREMONY_DUPLICATE_LIMIT_REACHED, cap=duplicate_cap)
        return


async def _find_reusable_draft(
    db: AsyncSession,
    *,
    user_id: int,
    type_id: int,
    primary_nid: str | None,
    secondary_nid: str | None,
) -> int | None:
    """The caller's own unfinished registration for these same beneficiaries.

    Step 2 gets re-entered far more often than it gets completed in one sitting:
    the host closes the tab on the payment step, comes back later and fills the
    same form again. Inserting a second row there is what made the duplicate cap
    fire against the host's *own* abandoned draft. Matching on
    (host, type, beneficiary national ids) lets the second pass edit the first
    row, so repeated attempts converge on a single ceremony instead of piling up
    drafts that each consume a cap slot.

    Only national-ID-bearing drafts are matched. Without one there is no stable
    identity to justify «this is the same ceremony again» — and a type whose
    roles carry no national ID has no cap to unblock either.
    """
    if primary_nid is None:
        return None
    stmt = (
        select(Ceremony.id)
        .where(Ceremony.host_user_id == user_id)
        .where(Ceremony.ceremony_type_id == type_id)
        .where(Ceremony.status == CEREMONY_STATUS_PENDING_PAYMENT)
        .where(Ceremony.beneficiary_primary_national_id == primary_nid)
        .where(
            Ceremony.beneficiary_secondary_national_id == secondary_nid
            if secondary_nid is not None
            else Ceremony.beneficiary_secondary_national_id.is_(None)
        )
        .order_by(Ceremony.id.desc())
        .limit(1)
    )
    row = (await db.execute(stmt)).first()
    return int(row[0]) if row is not None else None


def _validate_event_date(
    date_rule: str,
    date_past_window_days: int | None,
    event_date: date,
    default_past_window_days: int,
) -> None:
    """Config-driven event-date constraint (ADR 0025).

    * ``future_only`` — event_date must be today or later.
    * ``past_window`` — event_date may be in the past up to N days (per-type
      ``date_past_window_days``, falling back to the system-setting default).
    * ``none`` (or unknown) — no date constraint.
    """
    today = date.today()
    if date_rule == "future_only":
        if event_date < today:
            raise app_error(400, ErrorCode.CEREMONY_DATE_MUST_BE_FUTURE)
        return
    if date_rule == "past_window":
        window = (
            date_past_window_days if date_past_window_days is not None else default_past_window_days
        )
        delta_days = (today - event_date).days
        if delta_days > window:
            raise app_error(400, ErrorCode.CEREMONY_DATE_OUT_OF_WINDOW, max_past_days=window)


async def enforce_event_date_rule(
    db: AsyncSession,
    *,
    date_rule: str,
    date_past_window_days: int | None,
    event_date: date,
) -> None:
    """Apply a type's date rule, resolving the system-wide default window.

    The single entry point for the date rule: the wizard calls it at
    registration and ``svc_update_ceremony`` calls it when a host moves the
    date of a published ceremony (MI-2), so a post-publish edit can never
    reach a date the wizard would have refused.
    """
    default_past_window = await _read_int_setting(
        db,
        "ceremony.funeral_past_date_window_days",
        _DEFAULT_FUNERAL_PAST_DATE_WINDOW_DAYS,
    )
    _validate_event_date(date_rule, date_past_window_days, event_date, default_past_window)


def _type_requires_death_inquiry(date_rule: str) -> bool:
    """Whether a type needs the death-inquiry verification gate.

    ADR 0025 did not add a dedicated config column for this, so the
    ``past_window`` date rule (the signal that the ceremony is a past event for
    a person who can't self-confirm — funeral semantics) doubles as the marker.
    This preserves the exact wedding(future_only)/funeral(past_window)
    behaviour; when a dedicated ``requires_death_inquiry`` column is added, only
    this one helper changes.
    """
    return date_rule == "past_window"


def _resolve_beneficiaries(
    roles: Sequence[RowMapping],
    primary: BeneficiaryIn,
    secondary: BeneficiaryIn | None,
) -> tuple[str | None, str | None]:
    """Validate the submitted beneficiaries against the type's role config.

    ``roles`` is the type's role list ordered by ``sort_order`` (slot 0 →
    primary, slot 1 → secondary). Returns ``(primary_nid, secondary_nid)`` —
    each ``None`` when the corresponding role does not require a national id.

    Rules (ADR 0025):
      * A national id is required+validated only when the role's
        ``needs_national_id`` flag is set.
      * A secondary beneficiary is accepted only when the type defines two
        roles; it is required when that second role is ``is_required``.
      * When both beneficiaries carry a national id they must be distinct.
    """
    n_roles = len(roles)

    # ── primary slot ──
    primary_needs_nid = bool(roles[0]["needs_national_id"]) if n_roles >= 1 else False
    primary_nid: str | None = None
    if primary_needs_nid:
        if not primary.national_id or not is_valid_iranian_national_id(primary.national_id):
            raise app_error(400, ErrorCode.NATIONAL_ID_INVALID, field="beneficiary_primary")
        primary_nid = primary.national_id

    # ── secondary slot ──
    secondary_nid: str | None = None
    if n_roles < 2:
        if secondary is not None:
            raise app_error(
                400,
                ErrorCode.VALIDATION,
                reason="this ceremony type does not accept a secondary beneficiary",
            )
    else:
        if secondary is None:
            if bool(roles[1]["is_required"]):
                raise app_error(
                    400,
                    ErrorCode.VALIDATION,
                    reason="this ceremony type requires a secondary beneficiary",
                )
        elif bool(roles[1]["needs_national_id"]):
            if not secondary.national_id or not is_valid_iranian_national_id(secondary.national_id):
                raise app_error(400, ErrorCode.NATIONAL_ID_INVALID, field="beneficiary_secondary")
            secondary_nid = secondary.national_id

    # ── distinctness ──
    if primary_nid and secondary_nid and primary_nid == secondary_nid:
        raise app_error(400, ErrorCode.CEREMONY_BENEFICIARY_NID_DUPLICATE)

    return primary_nid, secondary_nid


# ─────────────── step 1 — host identity ───────────────


async def svc_step1_verify_host_identity(
    db: AsyncSession, user_id: int, payload: HostIdentityStep1In
) -> HostIdentityStep1Out:
    """Validate + persist host identity fields on the User row.

    MVP: ``identity_verified_toggle=True`` is treated as proof of identity
    and stamps ``host_identity_verified_at = now``. When the NIO adapter
    lands, the toggle is replaced by a real call here.

    A fresh step-up OTP (``operations.auth.stepup``) is required whenever the
    toggle is set — the self-attestation toggle alone proves nothing about
    phone control, so it must not be the sole gate on a sensitive identity
    stamp. Not required when the toggle is false (a benign field save).
    """
    if payload.identity_verified_toggle:
        await require_stepup_otp(user_id)

    if not is_valid_iranian_national_id(payload.national_id):
        raise app_error(400, ErrorCode.NATIONAL_ID_INVALID)

    # Anti-evasion: a suspended person must not become a host again via a fresh
    # phone/account. national_id is the durable identity anchor.
    await _enforce_national_id_not_suspended(db, payload.national_id)

    min_age = await _read_int_setting(db, "host.min_age_years", _DEFAULT_HOST_MIN_AGE_YEARS)
    if age_in_years(payload.birth_date) < min_age:
        raise app_error(400, ErrorCode.HOST_AGE_TOO_LOW, min_age=min_age)

    await _enforce_unique_national_id(db, payload.national_id, user_id)

    values: dict[str, object] = {
        "national_id": payload.national_id,
        "birth_date": payload.birth_date,
    }
    if payload.identity_verified_toggle:
        values["host_identity_verified_at"] = datetime.now(UTC)

    await db.execute(update(User).where(User.id == user_id).values(**values))

    # Re-read for the response.
    stmt = select(
        User.id,
        User.national_id,
        User.birth_date,
        User.host_identity_verified_at,
    ).where(User.id == user_id)
    row = (await db.execute(stmt)).mappings().first()
    if row is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    return HostIdentityStep1Out(
        user_id=int(row["id"]),
        national_id=str(row["national_id"]),
        birth_date=row["birth_date"],
        host_identity_verified_at=row["host_identity_verified_at"],
    )


# ─────────────── step 2 — ceremony draft ───────────────


async def svc_step2_save_ceremony_draft(
    db: AsyncSession, user_id: int, payload: CeremonyDraftStep2In
) -> CeremonyDraftStep2Out:
    """Create — or re-edit — the Ceremony row in ``pending_payment`` status.

    Re-entrant: when the host already has an unfinished draft of the same type
    for the same beneficiary national IDs, that row is updated in place rather
    than a second one inserted (see :func:`_find_reusable_draft`).

    Guards:
      * Host profile complete (``full_name`` set).
      * Host identity verified (``host_identity_verified_at`` set). Identity is
        proven once via the profile-driven Shahkar inquiry (mobile↔national_id↔
        name match) — see ADR 0024. The SHEBA owner-name match at withdrawal is
        a separate, later gate. National-ID verification is the gate for
        *creating* a ceremony; SHEBA match is the gate for *withdrawing* funds.
      * Ceremony type active.
      * Beneficiary national IDs valid + distinct (for wedding).
      * Province/city pair valid.
      * Date in the allowed window for the type.
      * Uniqueness constraint (ADR 0020 §2.1).
      * Funeral: ``death_inquiry_verified_toggle`` set.
    """
    # 1. Host must have a complete profile (full_name set) AND a verified
    #    national identity (Shahkar, recorded in the profile — ADR 0024).
    host_row = (
        (
            await db.execute(
                select(User.host_identity_verified_at, User.full_name).where(User.id == user_id)
            )
        )
        .mappings()
        .first()
    )
    if host_row is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    if host_row["full_name"] is None:
        raise app_error(403, ErrorCode.PROFILE_INCOMPLETE)
    if host_row["host_identity_verified_at"] is None:
        raise app_error(403, ErrorCode.HOST_IDENTITY_NOT_VERIFIED)

    # Host display name is server-derived, never client-supplied: it comes from
    # the authenticated user's own profile so no crafted payload can register a
    # ceremony under another person's name.
    host_name = str(host_row["full_name"]).strip()

    # 2. Type must exist + be active. Rule config is read from the same row.
    type_row = await _get_ceremony_type_by_code(db, payload.ceremony_type_code)
    if type_row is None:
        raise app_error(404, ErrorCode.CEREMONY_TYPE_NOT_FOUND)
    if not type_row["is_active"]:
        raise app_error(400, ErrorCode.CEREMONY_TYPE_INACTIVE, type_code=payload.ceremony_type_code)

    type_id = int(type_row["id"])
    date_rule = str(type_row["date_rule"])
    duplicate_rule = str(type_row["duplicate_rule"])
    duplicate_cap = int(type_row["duplicate_cap"])

    # Principal-character roles drive how many beneficiaries are expected and
    # which of them need a national id (ADR 0025).
    roles = await crud_list_type_roles(db, type_id)

    # 3. Beneficiary validation — derived from the role config.
    primary = payload.beneficiary_primary
    secondary = payload.beneficiary_secondary
    primary_nid, secondary_nid = _resolve_beneficiaries(roles, primary, secondary)

    # 3a. Neither principal character may be a person an admin has suspended.
    #     Checked here rather than on the host alone because a fabricated
    #     ceremony is re-created by naming the same people from a *different*
    #     account — blocking only the host leaves that route open.
    from operations.admin.identity_suspension.service import (
        assert_beneficiary_nids_not_suspended,
    )

    await assert_beneficiary_nids_not_suspended(
        db, [nid for nid in (primary_nid, secondary_nid) if nid]
    )

    # 3b. Death-inquiry gate (past_window types only — funeral semantics).
    if _type_requires_death_inquiry(date_rule) and not payload.death_inquiry_verified_toggle:
        raise app_error(400, ErrorCode.CEREMONY_DEATH_INQUIRY_NOT_VERIFIED)

    # 4. Province / city. Stored in the canonical spelling so rows stay
    # comparable regardless of which spelling the client sent.
    province = canonical_province(payload.event_province)
    if province is None:
        raise app_error(400, ErrorCode.CEREMONY_PROVINCE_INVALID, province=payload.event_province)
    city = canonical_city(province, payload.event_city)
    if city is None:
        raise app_error(
            400,
            ErrorCode.CEREMONY_CITY_INVALID,
            province=payload.event_province,
            city=payload.event_city,
        )

    # 5. Event-date window (config-driven).
    await enforce_event_date_rule(
        db,
        date_rule=date_rule,
        date_past_window_days=type_row["date_past_window_days"],
        event_date=payload.event_date,
    )

    # 6. Re-entry: is this the host filling in the *same* registration again?
    #    Found before the cap runs so the draft can be excluded from its own count.
    draft_id = await _find_reusable_draft(
        db,
        user_id=user_id,
        type_id=type_id,
        primary_nid=primary_nid,
        secondary_nid=secondary_nid,
    )

    # 7. Uniqueness cap (config-driven anti-fraud).
    await _enforce_ceremony_uniqueness_constraint(
        db,
        type_id=type_id,
        duplicate_rule=duplicate_rule,
        duplicate_cap=duplicate_cap,
        primary_nid=primary_nid,
        secondary_nid=secondary_nid,
        exclude_ceremony_id=draft_id,
    )

    # 8. Snapshot setup_fee from SYSTEM_SETTING at create time.
    setup_fee = await _read_int_setting(db, "ceremony.setup_fee", _DEFAULT_SETUP_FEE_RIAL)

    # 9. Build Ceremony row.
    death_inquiry_ts = (
        datetime.now(UTC)
        if _type_requires_death_inquiry(date_rule) and payload.death_inquiry_verified_toggle
        else None
    )

    values: dict[str, Any] = {
        "ceremony_type_id": type_id,
        "host_name": host_name,
        "event_date": payload.event_date,
        "event_time": payload.event_time,
        "cover_image_url": payload.cover_image_url,
        "beneficiary_primary_name": primary.name,
        "beneficiary_primary_national_id": primary_nid,
        "beneficiary_secondary_name": secondary.name if secondary else None,
        "beneficiary_secondary_national_id": secondary_nid,
        "event_province": province,
        "event_city": city,
        "event_venue_name": payload.event_venue_name,
        "event_venue_location": (
            payload.event_venue_location.model_dump() if payload.event_venue_location else None
        ),
        "setup_fee_amount": setup_fee,
        "death_inquiry_verified_at": death_inquiry_ts,
    }

    if draft_id is not None:
        # Editing the existing draft in place. The legal snapshot is dropped
        # because it was taken against the *old* values (ADR 0026 pins the exact
        # accepted text): carrying it forward would let the host pay the setup
        # fee against a contract naming a date or venue they have since changed.
        # Step 3 takes a fresh acceptance before the gateway is called.
        await db.execute(
            update(Ceremony)
            .where(Ceremony.id == draft_id)
            .where(Ceremony.host_user_id == user_id)
            .where(Ceremony.status == CEREMONY_STATUS_PENDING_PAYMENT)
            .values(
                **values,
                legal_terms_accepted_at=None,
                legal_terms_version=None,
                legal_terms_document_id=None,
                legal_terms_content_hash=None,
                legal_terms_rendered_html=None,
                legal_terms_rendered_hash=None,
                legal_terms_accepted_ip=None,
                legal_terms_accepted_user_agent=None,
            )
        )
        return CeremonyDraftStep2Out(
            ceremony_id=draft_id,
            status=CEREMONY_STATUS_PENDING_PAYMENT,
            setup_fee_amount=setup_fee,
        )

    ceremony = Ceremony(
        host_user_id=user_id,
        slug=None,
        short_code=None,
        status=CEREMONY_STATUS_PENDING_PAYMENT,
        is_public=True,
        **values,
    )
    db.add(ceremony)
    await db.flush()

    return CeremonyDraftStep2Out(
        ceremony_id=ceremony.id,
        status=CEREMONY_STATUS_PENDING_PAYMENT,
        setup_fee_amount=setup_fee,
    )


async def svc_get_ceremony_draft(
    db: AsyncSession, *, user_id: int, ceremony_id: int
) -> CeremonyDraftResumeOut:
    """Read back an unfinished registration so the wizard can resume it.

    A host who closed the tab on the payment step has a real ceremony row and
    no way back to it from the browser — the wizard's own state lives in
    sessionStorage and does not survive. This is that way back.
    """
    row = await crud_get_ceremony_draft(db, ceremony_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    status = str(row["status"])
    if status != CEREMONY_STATUS_PENDING_PAYMENT:
        raise app_error(409, ErrorCode.CEREMONY_NOT_PENDING_PAYMENT, status=status)

    location = row["event_venue_location"]
    secondary_name = row["beneficiary_secondary_name"]
    return CeremonyDraftResumeOut(
        ceremony_id=int(row["id"]),
        status=status,
        setup_fee_amount=int(row["setup_fee_amount"]),
        ceremony_type_code=str(row["ceremony_type_code"]),
        beneficiary_primary=BeneficiaryOut(
            name=str(row["beneficiary_primary_name"] or ""),
            national_id=row["beneficiary_primary_national_id"],
        ),
        beneficiary_secondary=(
            BeneficiaryOut(
                name=str(secondary_name),
                national_id=row["beneficiary_secondary_national_id"],
            )
            if secondary_name
            else None
        ),
        event_date=row["event_date"],
        event_time=row["event_time"],
        event_province=row["event_province"],
        event_city=row["event_city"],
        event_venue_name=row["event_venue_name"],
        event_venue_location=(VenueLocation(**location) if isinstance(location, dict) else None),
        legal_terms_accepted=row["legal_terms_accepted_at"] is not None,
    )


# ─────────────── step 3 — setup-fee payment ───────────────


async def svc_step3_initiate_setup_payment(
    db: AsyncSession,
    *,
    user_id: int,
    ceremony_id: int,
    payload: SetupPaymentStep3In,
    api_base: str,
    accepted_ip: str | None = None,
    accepted_user_agent: str | None = None,
    return_origin: str | None = None,
    callback_path: str = "/api/ceremonies/setup_payment_return",
) -> SetupPaymentStep3Out:
    """Snapshot legal terms and hand off to the payment gateway (W-1: no card creation).

    Bank card management is now fully decoupled from the wizard and lives in
    the host's profile (GET/POST /api/bank-cards). ceremony.bank_card_id is no
    longer set here; settlement reads from the host's default BankCard at
    withdrawal time.

    Legal acceptance is recorded as an immutable snapshot (ADR 0026): the
    active published ``agreement_documents`` row is pinned by FK + content hash,
    alongside the accepting host's IP + user-agent, so the exact accepted text
    is provable even after a newer version is published.

    A fresh step-up OTP (``operations.auth.stepup``) is required immediately
    before the contract is signed — proves the current session holder still
    controls the phone before an irreversible, money-moving legal acceptance,
    the same gate the identity-verification and bank-card writes already carry.
    """
    # 1. Ceremony must belong to the host and still be pending_payment.
    cer_row = (
        (
            await db.execute(
                select(
                    Ceremony.id,
                    Ceremony.host_user_id,
                    Ceremony.status,
                    Ceremony.setup_fee_amount,
                    ceremony_display_name_expr().label("display_name"),
                )
                .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
                .where(Ceremony.id == ceremony_id)
            )
        )
        .mappings()
        .first()
    )
    if cer_row is None or int(cer_row["host_user_id"]) != user_id:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    if cer_row["status"] != CEREMONY_STATUS_PENDING_PAYMENT:
        raise app_error(409, ErrorCode.CEREMONY_NOT_PENDING_PAYMENT, status=cer_row["status"])

    # 2. Legal terms.
    if not payload.legal_terms_accepted:
        raise app_error(400, ErrorCode.LEGAL_TERMS_NOT_ACCEPTED)

    # 2b. Step-up OTP gate — consumed only after the cheap preconditions above
    #     pass, so a fresh code is never burned on a 404/409/legal rejection.
    #     Single-use: the verified flag is deleted here, matching the identity
    #     and bank-card writes.
    await require_stepup_otp(user_id)

    # 3. Snapshot the active agreement as an immutable acceptance record (ADR 0026).
    #    The active published row is pinned by FK (legal_terms_document_id) + its
    #    content hash; ip + user-agent + timestamp form the acceptance trail.
    #    Reading the active row before initiating payment means we never charge a
    #    host we cannot record an acceptance for (404 AGREEMENT_NOT_FOUND first).
    #
    #    The contract's parameters are resolved and frozen here too. `signed_at`
    #    is computed once and used for both the rendered text and the acceptance
    #    timestamp, so the date printed inside the contract and the date recorded
    #    against it can never disagree.
    from operations.ceremony.service import svc_build_contract
    from operations.legal.service import compute_content_hash

    signed_at = datetime.now(UTC)
    active, rendered_html, _parameters, problems = await svc_build_contract(
        db,
        ceremony_id=ceremony_id,
        user_id=user_id,
        signed_at=signed_at,
    )
    #    Refuse to take money for a contract that would name a blank or a
    #    malformed national ID. The host is sent back with the exact field list
    #    so they can fix it in step 2 — catching it here, before the gateway,
    #    is the difference between an edit and a refund.
    if problems:
        raise app_error(
            400,
            ErrorCode.CONTRACT_PARAMETERS_INVALID,
            problems=problems,
        )

    await db.execute(
        update(Ceremony)
        .where(Ceremony.id == ceremony_id)
        .values(
            legal_terms_accepted_at=signed_at,
            legal_terms_version=f"v{int(active['version_number'])}",
            legal_terms_document_id=int(active["id"]),
            legal_terms_content_hash=str(active["content_hash"]),
            legal_terms_rendered_html=rendered_html,
            legal_terms_rendered_hash=compute_content_hash(rendered_html),
            legal_terms_accepted_ip=accepted_ip,
            legal_terms_accepted_user_agent=accepted_user_agent,
        )
    )

    # 4. Initiate payment.
    setup_fee = int(cer_row["setup_fee_amount"])
    idempotency_key = uuid.uuid4().hex
    callback_url = f"{api_base.rstrip('/')}{callback_path}"
    client = PaymentClient(api_base=api_base)
    init_result = await client.initiate_for_ceremony_setup(
        db,
        ceremony_id=ceremony_id,
        amount=setup_fee,
        description=f"کارمزد ثبت مراسم — {str(cer_row['display_name'])[:120]}",
        callback_url=callback_url,
        idempotency_key=idempotency_key,
        metadata={"ceremony_id": ceremony_id, "purpose": "ceremony_setup"},
        # Where to send the browser after the gateway returns — the origin the
        # host actually started from, not a fixed configured host.
        return_origin=return_origin,
        owner_user_id=user_id,
    )

    return SetupPaymentStep3Out(
        ceremony_id=ceremony_id,
        payment_transaction_id=init_result.payment_transaction_id,
        payment_url=init_result.payment_url,
        setup_fee_amount=setup_fee,
    )


# ─────────────── post-verify: publish ───────────────


class _PublishResult(TypedDict):
    ceremony_id: int
    slug: str | None
    short_code: str | None
    status: str
    already_published: bool


async def svc_publish_after_verify(
    db: AsyncSession, ceremony_id: int, payment_transaction_id: int | None
) -> _PublishResult:
    """Transition pending_payment → published.

    Idempotent: if the row is already published, return the existing
    identifiers without re-generating slug/short_code.

    Emits a ``ceremony.published`` event via the payment events stream so
    downstream consumers (notifications, audit) can react.
    """
    cer = (
        (
            await db.execute(
                select(
                    Ceremony.id,
                    ceremony_display_name_expr().label("display_name"),
                    Ceremony.status,
                    Ceremony.slug,
                    Ceremony.short_code,
                    Ceremony.setup_fee_amount,
                    Ceremony.setup_payment_transaction_id,
                )
                .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
                .where(Ceremony.id == ceremony_id)
            )
        )
        .mappings()
        .first()
    )
    if cer is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    if cer["status"] == CEREMONY_STATUS_PUBLISHED:
        return {
            "ceremony_id": int(cer["id"]),
            "slug": cer["slug"],
            "short_code": cer["short_code"],
            "status": CEREMONY_STATUS_PUBLISHED,
            "already_published": True,
        }

    if cer["status"] != CEREMONY_STATUS_PENDING_PAYMENT:
        raise app_error(409, ErrorCode.CEREMONY_NOT_PENDING_PAYMENT, status=cer["status"])

    slug = await _allocate_unique_slug(db, str(cer["display_name"]))
    short_code = await _allocate_unique_short_code(db)
    now_ts = datetime.now(UTC)
    await db.execute(
        update(Ceremony)
        .where(Ceremony.id == ceremony_id)
        .values(
            slug=slug,
            short_code=short_code,
            status=CEREMONY_STATUS_PUBLISHED,
            published_at=now_ts,
            setup_payment_transaction_id=payment_transaction_id,
        )
    )

    # Auto-post the accounting document for the setup fee: gateway debit (the
    # host's rials arrived) / setup-fee-revenue credit (none of it is owed
    # back — unlike a gift, a fee is Aeino's outright). Posted here rather than
    # on payment verification because this is the transition that happens
    # exactly once per ceremony, which is what keeps the entry unique.
    await _post_setup_fee_journal_entry(
        db,
        ceremony_id=ceremony_id,
        amount=int(cer["setup_fee_amount"] or 0),
    )

    # Emit event — fire-and-forget. Redis outage must not roll back the
    # commit; the publication is already persisted.
    try:
        from operations.payment.events import publish_payment_event

        await publish_payment_event(
            "ceremony.published",
            {
                "ceremony_id": ceremony_id,
                "slug": slug,
                "short_code": short_code,
                "payment_transaction_id": payment_transaction_id,
            },
        )
    except Exception as err:  # pragma: no cover — defensive
        logger.warning("Failed to emit ceremony.published: %s", err)

    # Dispatch the published-confirmation SMS to the host (in-app copy is
    # fetched by the FE via /api/notifications/rendered-message). Failures
    # are logged on the Notification row but never raise — a missed SMS
    # must not undo the publish.
    try:
        from operations.notification.service import svc_dispatch_ceremony_published

        await svc_dispatch_ceremony_published(db, ceremony_id=ceremony_id)
    except Exception as err:  # pragma: no cover — defensive
        logger.warning(
            "ceremony.published SMS dispatch crashed for ceremony %s: %s",
            ceremony_id,
            err,
        )

    return {
        "ceremony_id": ceremony_id,
        "slug": slug,
        "short_code": short_code,
        "status": CEREMONY_STATUS_PUBLISHED,
        "already_published": False,
    }


async def _post_setup_fee_journal_entry(db: AsyncSession, *, ceremony_id: int, amount: int) -> None:
    """Auto-post the setup-fee accounting document for a freshly published ceremony.

    Mirrors the invitation-fee entry (``operations.invitation.service``): both
    are a fee the host pays Aeino, so both are a single gateway debit against a
    revenue credit, with no host payable in between.

    Idempotent per ceremony through the accounting layer's source guard, and
    unreachable a second time anyway — the caller returns early once the row is
    ``published``. Best-effort: a misconfigured account must never undo a
    publication the host has already paid for.
    """
    # A zero fee is a seeded/waived ceremony: no money moved, so no document.
    if amount <= 0:
        return

    from operations.admin.accounting.service import svc_try_post_auto_entry

    await svc_try_post_auto_entry(
        db,
        journal_type="ceremony_setup",
        source_entity_type="ceremony_setup",
        source_entity_id=ceremony_id,
        description=f"کارمزد ثبت مراسم — مراسم #{ceremony_id}",
        lines=[
            {"account": "gateway", "debit": amount},
            {"account": "setup_fee_revenue", "credit": amount},
        ],
        entity_snapshot={"ceremony_id": ceremony_id, "setup_fee_amount": amount},
    )


# ─────────────── retry: re-initiate setup payment ───────────────


async def svc_retry_setup_payment(
    db: AsyncSession,
    *,
    user_id: int,
    ceremony_id: int,
    api_base: str,
    return_origin: str | None = None,
    callback_path: str = "/api/ceremonies/setup_payment_return",
) -> CeremonySetupPaymentRetryOut:
    """Re-initiate the setup payment for a ceremony stuck in pending_payment.

    This is the *payment failed* path, not the *never got that far* path: it
    requires an accepted agreement (step 3 already ran) and reuses it. A draft
    abandoned before acceptance is rejected with ``CEREMONY_SETUP_NOT_STARTED``
    and has to go back through step 3, which is where consent is captured.

    Each retry gets a fresh idempotency key + transaction row; older failed
    transactions remain in the audit history.
    """
    cer = (
        (
            await db.execute(
                select(
                    Ceremony.id,
                    Ceremony.host_user_id,
                    Ceremony.status,
                    Ceremony.setup_fee_amount,
                    ceremony_display_name_expr().label("display_name"),
                    Ceremony.legal_terms_accepted_at,
                )
                .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
                .where(Ceremony.id == ceremony_id)
            )
        )
        .mappings()
        .first()
    )
    if cer is None or int(cer["host_user_id"]) != user_id:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    if cer["status"] != CEREMONY_STATUS_PENDING_PAYMENT:
        raise app_error(409, ErrorCode.CEREMONY_NOT_PENDING_PAYMENT, status=cer["status"])
    if cer["legal_terms_accepted_at"] is None:
        # Nothing to retry — the host abandoned the wizard before accepting the
        # agreement, so no contract was ever snapshotted. Reported as its own
        # code so the client sends them back into step 3 instead of showing
        # «this ceremony's status is not eligible for payment», which is both
        # wrong (the status is exactly right) and a dead end.
        raise app_error(409, ErrorCode.CEREMONY_SETUP_NOT_STARTED)

    idempotency_key = uuid.uuid4().hex
    callback_url = f"{api_base.rstrip('/')}{callback_path}"
    client = PaymentClient(api_base=api_base)
    init_result = await client.initiate_for_ceremony_setup(
        db,
        ceremony_id=ceremony_id,
        amount=int(cer["setup_fee_amount"]),
        description=f"کارمزد ثبت مراسم — {str(cer['display_name'])[:120]}",
        callback_url=callback_url,
        idempotency_key=idempotency_key,
        metadata={
            "ceremony_id": ceremony_id,
            "purpose": "ceremony_setup",
            "retry": True,
        },
        return_origin=return_origin,
        owner_user_id=user_id,
    )
    return CeremonySetupPaymentRetryOut(
        ceremony_id=ceremony_id,
        payment_transaction_id=init_result.payment_transaction_id,
        payment_url=init_result.payment_url,
    )


# ─────────────── admin override helpers (used by admin endpoints — next slice) ───────────────


async def svc_set_bank_card_sheba_owner_verified(
    db: AsyncSession, *, card_id: int, owner_user_id: int
) -> None:
    """Stamp BANK_CARD.sheba_owner_verified_at = now.

    Used both by the host step-3 flow (toggle on the wizard) and the admin
    override endpoint. The card row must belong to ``owner_user_id``.
    """
    card = await crud_get_card(db, card_id, owner_user_id)
    if card is None:
        raise app_error(404, ErrorCode.NOT_FOUND, resource="bank_card")
    await crud_set_sheba_owner_verified(db, card_id, owner_user_id)


__all__ = [
    "svc_get_ceremony_draft",
    "svc_publish_after_verify",
    "svc_retry_setup_payment",
    "svc_set_bank_card_sheba_owner_verified",
    "svc_step1_verify_host_identity",
    "svc_step2_save_ceremony_draft",
    "svc_step3_initiate_setup_payment",
]
