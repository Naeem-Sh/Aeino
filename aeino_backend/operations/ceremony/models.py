"""SQLAlchemy models for the ceremony module: CeremonyType and Ceremony.

Schema v2 (ADR 0020): registration is a three-step wizard. Ceremony rows
land in `pending_payment` until the setup-fee transaction verifies, at
which point the row gains slug + short_code and transitions to `published`.
"""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    desc,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin

# Status values (App-layer enum, stored as String for migration cheapness).
# Valid: pending_payment | published | closed | archived | expired
CEREMONY_STATUS_PENDING_PAYMENT = "pending_payment"
CEREMONY_STATUS_PUBLISHED = "published"
CEREMONY_STATUS_CLOSED = "closed"
CEREMONY_STATUS_ARCHIVED = "archived"
CEREMONY_STATUS_EXPIRED = "expired"

# Why a ceremony reached `closed` (ADR 0028, extended by ADR 0040). Stored on
# Ceremony.closed_reason.
CEREMONY_CLOSED_REASON_HOST = "host"
CEREMONY_CLOSED_REASON_GIFT_WINDOW = "gift_window_expired"
CEREMONY_CLOSED_REASON_NO_GIFT = "no_gift_received"


class CeremonyType(Base, IntPK, TimestampMixin):
    __tablename__ = "ceremony_types"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name_fa: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    # ─── Per-type rule config (ADR 0025) ───
    # Data-driven validation that replaces the hardcoded wedding/funeral
    # branches in registration_v2. The service reads these from Phase 3 on;
    # the columns ship in the foundation migration with backfilled defaults.

    # 'future_only' | 'past_window' | 'none' — event-date constraint.
    date_rule: Mapped[str] = mapped_column(String(20), nullable=False, server_default="none")
    # Only used when date_rule == 'past_window' (e.g. funeral = 10 days).
    date_past_window_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 'pair' (unordered two-nid pair) | 'single' (primary nid) | 'none'.
    duplicate_rule: Mapped[str] = mapped_column(String(20), nullable=False, server_default="none")
    # Max ceremonies allowed before duplicate_rule blocks (0 = no cap).
    duplicate_cap: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class CeremonyTypeRole(Base, IntPK, TimestampMixin):
    """A principal character of a ceremony type (e.g. bride/groom for a
    wedding, the deceased for a funeral) — admin-configurable per type.

    At most two roles per type (ADR 0025): ``sort_order`` 0 maps to the
    ceremony's ``beneficiary_primary_*`` columns and 1 to
    ``beneficiary_secondary_*``. Values entered per ceremony still land in
    those fixed columns, so the anti-evasion uniqueness queries are
    unchanged — only the *labels* and *flags* are dynamic. ``key`` is stored
    as data (never used as a SQL identifier), which keeps the dynamic role
    set free of any injection surface.
    """

    __tablename__ = "ceremony_type_roles"

    ceremony_type_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ceremony_types.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    key: Mapped[str] = mapped_column(String(30), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(50), nullable=False)
    needs_national_id: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    __table_args__ = (
        UniqueConstraint("ceremony_type_id", "sort_order", name="uq_ctr_type_order"),
        UniqueConstraint("ceremony_type_id", "key", name="uq_ctr_type_key"),
    )


class Ceremony(Base, IntPK, TimestampMixin):
    __tablename__ = "ceremonies"

    host_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    ceremony_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ceremony_types.id"), nullable=False
    )
    # Display name of the host shown on the ceremony page. Defaults to
    # User.full_name at creation time but is editable per-ceremony (a host
    # may want a different display name, e.g. a family name instead of
    # their legal name). Nullable: existing pre-migration rows have no value
    # until backfilled; the wizard always sets it for new ceremonies.
    host_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Slug and short_code are NULL until the row transitions to `published`
    # (per ADR 0020 — generation gated behind setup-fee verify so a failed
    # payment doesn't permanently consume a slug).
    slug: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True, index=True)
    short_code: Mapped[str | None] = mapped_column(
        String(10), unique=True, nullable=True, index=True
    )

    event_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Free-text start time of the ceremony (e.g. "19:00" or "عصر"), shown to
    # guests on the confirmation screen as «زمان ... مورخ ...». Deliberately a
    # plain string, not a parsed clock time — a host can type whatever reads
    # naturally, same as `host_name`. Nullable on purpose: rows created before
    # this column existed carry no time, and the guest-facing row is hidden
    # rather than rendered half-empty.
    event_time: Mapped[str | None] = mapped_column(String(50), nullable=True)

    cover_image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending_payment"
    )
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    gift_target_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ─────── v2 fields (ADR 0020) ───────

    # Beneficiaries — primary is required, secondary only used for weddings.
    beneficiary_primary_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    beneficiary_primary_national_id: Mapped[str | None] = mapped_column(
        String(10), nullable=True, index=True
    )
    beneficiary_secondary_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    beneficiary_secondary_national_id: Mapped[str | None] = mapped_column(
        String(10), nullable=True, index=True
    )

    # Structured location (replaces free-text `location` going forward).
    event_province: Mapped[str | None] = mapped_column(String(50), nullable=True)
    event_city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    event_venue_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    event_venue_location: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    # Setup fee — snapshot from SYSTEM_SETTING.ceremony.setup_fee at create time.
    setup_fee_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    setup_payment_transaction_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_transactions.id"), nullable=True
    )

    # Legal terms snapshot (per ADR 0020 — proves which version host accepted).
    legal_terms_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    legal_terms_version: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Immutable agreement snapshot (ADR 0026). FK to the exact agreement_documents
    # row the host accepted (RESTRICT — a published/archived version a ceremony
    # points at can never be deleted) + a sha256 of its canonical HTML, so the
    # accepted text is provable even after the active version changes. The legal
    # trail (ip / user_agent / accepted_at) records the acceptance event itself.
    legal_terms_document_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("agreement_documents.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    legal_terms_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    legal_terms_accepted_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    legal_terms_accepted_user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # The contract as this host actually signed it: the published body with its
    # {tokens} resolved to this ceremony's own date, venue, parties and amount,
    # plus a sha256 of that exact text. `legal_terms_content_hash` above still
    # anchors the *template* version — the two answer different questions, and
    # a contract naming a date is only provable if the rendered copy is the one
    # that gets hashed. NULL on rows accepted before parameters existed; every
    # read path falls back to the template for those.
    legal_terms_rendered_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    legal_terms_rendered_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # External-verification timestamps (placeholders in MVP — service layer
    # sets them when the host toggles the "verified" switch; once NIO/Sahibe
    # connect, the service replaces the toggle with a real API call).
    death_inquiry_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Set when status transitions to published (after setup-fee verify).
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ─────── Gift-acceptance window (ADR 0028) ───────
    # The window opens on the FIRST gateway-verified gift and runs for
    # `SYSTEM_SETTING.ceremony.gift_window_hours`. Both timestamps are written
    # exactly once, inside the same transaction that marks that first gift paid,
    # and are never recomputed: a host is told a deadline, and an operator later
    # editing the setting must not silently move a deadline someone is relying
    # on. That also makes `gifts_close_at` the single authority both the
    # request-time guard and the scheduler read — they can never disagree.
    #
    # NULL on both = no gift has been paid yet, so the window has not started
    # and the ceremony accepts gifts indefinitely (until the host closes it).
    first_gift_paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Indexed: the scheduler sweeps `status='published' AND gifts_close_at <= now()`
    # on a 60s tick, and that must stay an index scan as the table grows.
    gifts_close_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    # When and why the ceremony reached `closed`. Support needs to tell a host
    # «you closed this» apart from «the window expired» apart from «nobody ever
    # gave» without reading the audit log, and the auto-close jobs need an
    # idempotency marker.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 'host' | 'gift_window_expired' | 'no_gift_received' — see
    # CEREMONY_CLOSED_REASON_* above.
    closed_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)

    # crud_list_ceremonies_for_host filters on host_user_id and sorts by
    # event_date desc, id desc (id as tiebreaker) — the host dashboard's
    # landing list, hit on every dashboard load. Composite index matches the
    # filter + sort so it stays an index scan instead of a full sort as the
    # table grows.
    __table_args__ = (
        Index(
            "ix_ceremonies_host_user_id_event_date_id",
            "host_user_id",
            desc("event_date"),
            desc("id"),
        ),
    )
