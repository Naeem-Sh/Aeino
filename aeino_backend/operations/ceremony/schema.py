"""Pydantic schemas for the ceremony module.

v2 (ADR 0020) introduces three step-scoped payloads for the registration
wizard. The legacy CeremonyCreate/CeremonyUpdate remain available for the
admin UI's direct-edit path.
"""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from errors import ErrorCode


class CeremonyTypeOut(BaseModel):
    id: int
    code: str
    name_fa: str

    model_config = ConfigDict(from_attributes=True)


class CeremonyTypeRoleOut(BaseModel):
    """A single principal-character slot of a ceremony type (ADR 0025)."""

    key: str
    label_fa: str
    needs_national_id: bool
    is_required: bool
    sort_order: int

    model_config = ConfigDict(from_attributes=True)


class CeremonyTypeConfigOut(BaseModel):
    """A ceremony type plus its roles and rule config — drives the wizard's
    dynamic principal-character inputs (ADR 0025)."""

    id: int
    code: str
    name_fa: str
    date_rule: str
    date_past_window_days: int | None
    duplicate_rule: str
    duplicate_cap: int
    roles: list[CeremonyTypeRoleOut]

    model_config = ConfigDict(from_attributes=True)


# ─────────────── v0.1 legacy schemas (kept for admin direct-edit) ───────────────


class CeremonyCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ceremony_type_id: int
    event_date: date
    is_public: bool = True
    gift_target_amount: int | None = None

    @field_validator("gift_target_amount")
    @classmethod
    def validate_target(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("gift_target_amount must be positive")
        return v


class CeremonyUpdate(BaseModel):
    """Post-publish edits by the host (venue, schedule, target, etc.).

    ``status`` is intentionally absent — status transitions use dedicated
    endpoints (wizard payment callback → published; POST /close; POST /archive).
    Accepting status here would let a host bypass the setup-fee gate (G-06).

    ``ceremony_type_id`` is locked once the wizard has run (ADR 0027, MI-2):
    the type decides the date rule, duplicate cap, death-inquiry gate,
    beneficiary roles and the guest-facing theme, none of which this edit
    path re-checks. It is rejected outright rather than silently ignored, so
    a client that tries never mistakes a no-op for a saved change.
    ``event_date`` stays editable (postponements are real) but the service
    re-runs the type's date rule on any changed value.
    """

    model_config = ConfigDict(extra="ignore")

    event_date: date | None = None
    # Editable post-publish so a host can fill in (or clear) the start time —
    # every ceremony created before this column existed has NULL here, and the
    # wizard is not re-runnable. Omitted ⇒ unchanged; explicit null ⇒ cleared.
    # Free text (not a parsed clock time) — see the note on CeremonyDraftStep2In.
    event_time: str | None = Field(None, max_length=50)
    is_public: bool | None = None
    gift_target_amount: int | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_type_change(cls, data: object) -> object:
        if isinstance(data, dict) and "ceremony_type_id" in data:
            raise PydanticCustomError(
                ErrorCode.CEREMONY_TYPE_LOCKED.value,
                "ceremony_type_id cannot be changed after registration",
            )
        return data

    @field_validator("gift_target_amount")
    @classmethod
    def validate_target(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("gift_target_amount must be positive")
        return v


# ─────────────── v2 wizard schemas (ADR 0020) ───────────────


class HostIdentityStep1In(BaseModel):
    """Step 1 — host identity verification.

    `identity_verified_toggle` is the MVP placeholder for the NIO/Sahibe
    Ahval lookup. When the real service lands, this field is removed and
    the service layer calls the external API instead.
    """

    model_config = ConfigDict(extra="ignore")

    national_id: str = Field(..., min_length=10, max_length=10)
    birth_date: date
    identity_verified_toggle: bool = False

    @field_validator("national_id")
    @classmethod
    def strip_nid(cls, v: str) -> str:
        return v.strip()


class HostIdentityStep1Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    national_id: str
    birth_date: date
    host_identity_verified_at: datetime | None


class BeneficiaryIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=2, max_length=200)
    # Optional at the schema layer: whether a national_id is required for this
    # beneficiary is decided per-role at the service layer from the ceremony
    # type's role config (ADR 0025, `needs_national_id`). The 10-digit length
    # constraint still applies whenever a value is supplied.
    national_id: str | None = Field(None, min_length=10, max_length=10)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        return v.strip()

    @field_validator("national_id")
    @classmethod
    def strip_nid(cls, v: str | None) -> str | None:
        return v.strip() if v is not None else v


class VenueLocation(BaseModel):
    """Lat/lng pin for the ceremony venue (optional map marker)."""

    model_config = ConfigDict(extra="ignore")

    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


class CeremonyDraftStep2In(BaseModel):
    """Step 2 — ceremony information."""

    model_config = ConfigDict(extra="ignore")

    # Any admin-defined active type code is accepted (ADR 0025) — the wizard is
    # no longer hardcoded to wedding/funeral. Format mirrors the type `code`
    # column (lowercase ASCII identifier); the value is only ever used as a
    # parametrised WHERE filter, never interpolated into SQL.
    ceremony_type_code: str = Field(..., min_length=2, max_length=30, pattern=r"^[a-z][a-z0-9_]*$")
    # NOTE: `host_name` is deliberately NOT accepted here. The host displayed on
    # the ceremony is always derived server-side from the authenticated user's
    # profile (`User.full_name` for `get_current_user().id`) so a crafted request
    # can never publish a ceremony under someone else's name. `extra="ignore"`
    # means an older client still sending the field gets it silently dropped
    # rather than a 422.
    beneficiary_primary: BeneficiaryIn
    beneficiary_secondary: BeneficiaryIn | None = None
    event_date: date
    # Free-text start time, e.g. "19:00" or "عصر" — deliberately not parsed as a
    # clock time (some hosts don't know/want an exact hour). Optional; the guest
    # screen omits the time row entirely when blank. Displayed verbatim, exactly
    # as the host typed it — no format validation.
    event_time: str | None = Field(None, max_length=50)
    event_province: str = Field(..., min_length=2, max_length=50)
    event_city: str = Field(..., min_length=2, max_length=100)
    event_venue_name: str = Field(..., min_length=2, max_length=200)
    event_venue_location: VenueLocation | None = None
    cover_image_url: str | None = Field(None, max_length=500)
    death_inquiry_verified_toggle: bool = False  # required for funeral only


class CeremonyDraftStep2Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    status: str
    setup_fee_amount: int


class BeneficiaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    national_id: str | None


class CeremonyDraftResumeOut(BaseModel):
    """Everything the registration wizard needs to pick a draft back up.

    Deliberately a separate read from ``CeremonyOut``: it echoes the beneficiary
    national IDs, which the host's ordinary detail view has no reason to carry
    on every poll. Host-scoped and restricted to ``pending_payment`` rows — a
    published ceremony is edited through the ceremony endpoints, not the wizard.
    """

    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    status: str
    setup_fee_amount: int
    ceremony_type_code: str
    beneficiary_primary: BeneficiaryOut
    beneficiary_secondary: BeneficiaryOut | None
    event_date: date
    event_time: str | None
    event_province: str | None
    event_city: str | None
    event_venue_name: str | None
    event_venue_location: VenueLocation | None
    # True once step 3 snapshotted an acceptance — the client uses it to choose
    # between resuming the agreement step and retrying the payment directly.
    legal_terms_accepted: bool


class BankCardIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    card_pan: str = Field(..., min_length=16, max_length=16)
    sheba: str = Field(..., min_length=26, max_length=26)
    holder_name: str = Field(..., min_length=2, max_length=100)
    sheba_owner_verified_toggle: bool = False

    @field_validator("card_pan", "sheba", "holder_name")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class SetupPaymentStep3In(BaseModel):
    """W-1: bank card creation removed from wizard; card management lives in profile."""

    model_config = ConfigDict(extra="ignore")

    legal_terms_accepted: bool


class SetupPaymentStep3Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    payment_transaction_id: int
    payment_url: str
    setup_fee_amount: int


class CeremonySetupPaymentRetryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    payment_transaction_id: int
    payment_url: str


# ─────────────── existing read schemas ───────────────


class CeremonyListItem(BaseModel):
    id: int
    # Derived from the ceremony type + its principal characters — a ceremony has
    # no stored title (see operations/ceremony/naming.py).
    display_name: str
    slug: str | None
    short_code: str | None
    event_date: date
    status: str
    # Gift-acceptance window (ADR 0028). NULL until the first gateway-verified
    # gift opens it; from then on the ceremony stops taking gifts at this
    # instant, whether or not the auto-close job has flipped `status` yet.
    gifts_close_at: datetime | None = None
    ceremony_type_code: str
    ceremony_type_name_fa: str
    gift_count: int = 0
    total_gifts_amount: int = 0

    model_config = ConfigDict(from_attributes=True)


class CeremonyListPageOut(BaseModel):
    items: list[CeremonyListItem]
    total: int
    page: int
    page_size: int

    model_config = ConfigDict(from_attributes=True)


class CeremonyOut(BaseModel):
    id: int
    display_name: str
    host_name: str | None
    slug: str | None
    short_code: str | None
    event_date: date
    event_time: str | None
    location: str | None
    location_lat: float | None
    location_lng: float | None
    status: str
    # Gift-acceptance window (ADR 0028) — the host's own view carries the full
    # picture: when the window opened, when it closes, and if it is already
    # closed, whether that was the host's doing or the deadline's.
    first_gift_paid_at: datetime | None = None
    gifts_close_at: datetime | None = None
    closed_at: datetime | None = None
    # 'host' | 'gift_window_expired' | 'no_gift_received' | None
    closed_reason: str | None = None
    is_public: bool
    gift_target_amount: int | None
    ceremony_type_id: int
    ceremony_type_name_fa: str
    host_user_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ContractParameterOut(BaseModel):
    """One resolved contract parameter, for the review block above the
    acceptance checkbox. The host reads their own values here — the date, the
    venue, the national IDs — and can go back a step to fix a wrong one before
    signing, which is the whole reason the block exists."""

    model_config = ConfigDict(from_attributes=True)

    placeholder: str
    group: str
    label: str
    value: str


class ContractProblemOut(BaseModel):
    """A parameter the contract references but the ceremony cannot satisfy.

    ``code`` is a stable identifier (``missing`` / ``invalid_national_id`` /
    ``invalid_phone``); the front-end owns the Persian wording, same as every
    other backend-reported error."""

    model_config = ConfigDict(from_attributes=True)

    placeholder: str
    label: str
    code: str


class LegalTermsOut(BaseModel):
    """The currently-active hosting agreement the host must accept in step 3
    (ADR 0026). Serves the immutable published row from ``agreement_documents``
    rather than the old editable ``SYSTEM_SETTING.legal.text_*`` value, so the
    FE renders the same sanitized HTML the acceptance snapshot will reference.

    When a ``ceremony_id`` is supplied, ``content_html`` is that ceremony's
    *rendered* contract — parameters resolved to real values — and
    ``parameters`` / ``problems`` carry the review data the wizard shows. Without
    one, the raw template is served with both lists empty."""

    model_config = ConfigDict(from_attributes=True)

    document_id: int
    version: str
    title: str | None
    content_html: str
    content_hash: str
    parameters: list[ContractParameterOut] = []
    problems: list[ContractProblemOut] = []


class AgreementAcceptedOut(BaseModel):
    """The *frozen* agreement version a host accepted for one ceremony (ADR 0026,
    AG-4). Always the snapshot the host accepted at registration — never the
    currently-active version. Because agreement rows are immutable and FK-locked
    (``ondelete=RESTRICT``), publishing a newer version never alters what this
    returns for an already-registered ceremony.

    ``accepted`` is False (with null detail fields) when the ceremony has no
    recorded acceptance yet (legacy rows or a draft that never reached step 3)."""

    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    accepted: bool
    document_id: int | None = None
    version: str | None = None
    version_number: int | None = None
    title: str | None = None
    content_html: str | None = None
    content_hash: str | None = None
    accepted_at: datetime | None = None
    # True when ``content_html`` is the copy rendered for this ceremony rather
    # than the shared template — false only for rows accepted before contract
    # parameters existed, which have no rendered snapshot to serve.
    personalized: bool = False


class CeremonyPersonaOut(BaseModel):
    """A principal character shown on the public ceremony page (ADR 0025 CR-5):
    the role label paired with the registered name (e.g. عروس → سارا). Names
    are allow-list validated at registration and rendered JSX-escaped — never
    via dangerouslySetInnerHTML."""

    label_fa: str
    name: str

    model_config = ConfigDict(from_attributes=True)


class CeremonyPublicOut(BaseModel):
    id: int
    display_name: str
    # Host display name — deliberately public. The whole purpose of the guest
    # confirmation screen is «who am I contributing to?». Server-derived from
    # the host's profile full_name; the host cannot set it per-ceremony.
    host_name: str | None
    short_code: str | None
    event_date: date
    # NULL on ceremonies created before the field existed, or when the host
    # left it blank — the guest screen falls back to a date-only row. Free
    # text, displayed verbatim (not a parsed clock time).
    event_time: str | None
    location: str | None
    location_lat: float | None
    location_lng: float | None
    status: str
    # Gift-acceptance window (ADR 0028). NULL until the first gateway-verified
    # gift opens it; from then on the ceremony stops taking gifts at this
    # instant, whether or not the auto-close job has flipped `status` yet.
    gifts_close_at: datetime | None = None
    is_public: bool
    gift_target_amount: int | None
    ceremony_type_name_fa: str
    ceremony_type_code: str
    # Role label + registered name pairs (ordered primary then secondary).
    # Empty when no beneficiary names are set (e.g. legacy rows).
    personas: list[CeremonyPersonaOut] = []

    model_config = ConfigDict(from_attributes=True)


class CeremonyStatsOut(BaseModel):
    """Live stats for a host's ceremony — paid gifts only."""

    model_config = ConfigDict(from_attributes=True)

    total_amount_rial: int
    gift_count: int
