"""Pydantic schemas for the gift module."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Payload-shape cap, not a business rule: it bounds one request, and the quote
# endpoint must accept exactly what initiate accepts or a guest could be quoted
# a price for a submission the charge path then rejects. Tier 3 (constant) —
# changing it changes the API contract, so it ships with a deploy.
MAX_HONOREES_PER_SUBMISSION = 20


class HonoreeIn(BaseModel):
    """One honoree to be recorded as a separate gift row.

    Each honoree in the ``GiftInitiateIn.honorees`` list becomes its own Gift
    row, all sharing one PaymentTransaction. The "از طرف" (on-behalf-of) field
    on each Gift is derived at display time from ``payer_name`` when
    ``is_proxy_gift = True``.

    ``amount`` is the per-honoree contribution in Rials — different honorees
    can carry different amounts (per product decision 2026-05-24).
    """

    name: str = Field(..., min_length=1, max_length=200)
    phone: str | None = Field(None, max_length=20)
    amount: int = Field(..., gt=0, description="Per-honoree amount in Rials")
    is_self: bool = Field(
        False,
        description=(
            "Client intent flag: this honoree IS the authenticated payer. When "
            "True, the server stamps name/phone from the session identity and "
            "IGNORES the client-supplied name/phone (anti-tamper). Never trusted "
            "for identity — only as intent."
        ),
    )

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name cannot be empty")
        return v

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None

    model_config = ConfigDict(extra="ignore")


class GiftInitiateIn(BaseModel):
    """Public-form payload to start a gift flow.

    The guest's identity is implicit (session cookie ⇒ payer_user_id). The
    server fetches the ceremony by short_code so the URL can be human-typed.

    Money is per-honoree: each entry in ``honorees`` carries its own
    ``amount``. The total payment charged to the gateway is the sum of all
    ``(honoree.amount + commission)`` values. When ``honorees`` is empty, a
    single self-gift is created in the payer's name using the top-level
    ``amount`` field.
    """

    ceremony_short_code: str = Field(..., min_length=4, max_length=10)
    ceremony_confirmed: Literal[True] = Field(
        ...,
        description=(
            "Guest must explicitly confirm the ceremony identity on the "
            "confirmation screen before this call is reachable. Anything "
            "other than literal true (including omission) is rejected."
        ),
    )
    amount: int | None = Field(
        None, gt=0, description="Amount in Rials, used only when honorees is empty (self-gift)."
    )
    honorees: list[HonoreeIn] = Field(default_factory=list, max_length=MAX_HONOREES_PER_SUBMISSION)
    # Co-contributors: phone numbers of people sharing this gift contribution.
    # Stored as a JSON-encoded snapshot on each Gift row — NOT a payment split.
    co_contributors: list[str] = Field(default_factory=list, max_length=MAX_HONOREES_PER_SUBMISSION)
    # Acknowledges a second direct gift in the payer's own name to a ceremony
    # they have already paid one on. Default False so an un-updated client is
    # always shown the confirmation first; the re-submit after the guest agrees
    # carries True and skips the guard. Proxy gifts never consult it.
    confirm_duplicate: bool = Field(
        False,
        description=(
            "Set True to bypass the second-self-gift confirmation guard "
            "(GIFT_DUPLICATE_SELF_NEEDS_CONFIRM) on re-submit."
        ),
    )

    @field_validator("ceremony_short_code")
    @classmethod
    def normalize_short_code(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("co_contributors")
    @classmethod
    def validate_co_contributors(cls, v: list[str]) -> list[str]:
        cleaned: list[str] = []
        for phone in v:
            phone = phone.strip()
            if phone:
                cleaned.append(phone)
        return cleaned

    model_config = ConfigDict(extra="ignore")


class GiftInitiateOut(BaseModel):
    """Returned to the public form so the browser can redirect to the gateway.

    One payment authority covers all gifts created in the same call. The
    frontend only ever cares about ``redirect_url``; the other fields exist
    so the host dashboard / tests can reason about the multi-row flow.
    """

    model_config = ConfigDict(from_attributes=True)

    gift_ids: list[int]
    gift_count: int
    commission_per_honoree: int
    total_amount: int
    payment_authority: str
    redirect_url: str


class GiftReturnOut(BaseModel):
    """Plain-JSON view of the result, used by tests and the frontend's polling."""

    model_config = ConfigDict(from_attributes=True)

    gift_id: int
    status: str
    error_code: str | None = None


class GiftListItem(BaseModel):
    """One gift row as the HOST sees it.

    Deliberately carries no payer identity and no ``is_proxy_gift`` flag: a
    gift someone paid on another guest's behalf must be indistinguishable from
    a direct one on every host surface, down to the network payload. The proxy
    distinction is admin-only — see ``operations/admin/host_ceremonies``.
    """

    id: int
    ceremony_id: int
    honoree_name: str
    is_cash_gift: bool = False  # True when payment_transaction_id IS NULL (host-recorded cash gift)
    amount: int
    commission_amount: int
    total_paid: int
    status: str
    paid_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CashGiftIn(BaseModel):
    """Host-recorded cash gift (no payment gateway involved).

    The host records a physical cash gift received at the ceremony. The gift
    is stored as ``status=paid`` immediately with no PaymentTransaction row.
    ``amount_toman`` is in Tomans; the service converts to Rials before storing.
    """

    ceremony_id: int = Field(..., gt=0)
    honoree_name: str = Field(..., min_length=1, max_length=200)
    amount_toman: int = Field(..., gt=0, description="Amount in Tomans")

    @field_validator("honoree_name")
    @classmethod
    def strip_honoree(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("honoree_name cannot be empty")
        return v

    model_config = ConfigDict(extra="ignore")


class GiftDetailOut(GiftListItem):
    """Same as list item plus a few extras a detail page wants.

    Host-facing, so the payer's identity (user id, phone) is omitted for the
    same reason ``GiftListItem`` omits ``payer_name``.
    """

    honoree_phone: str | None
    payment_transaction_id: int | None
    co_contributor_phones: list[str] = Field(default_factory=list)
    failed_at: datetime | None
    refunded_at: datetime | None
    failure_reason: str | None


class GiftListOut(BaseModel):
    """Paginated gift list returned to the host dashboard."""

    model_config = ConfigDict(from_attributes=True)

    items: list[GiftListItem]
    total_count: int
    total_paid_amount: int  # sum of amount for paid items only (Rials)


# ─────────────── My gifts (sent by current user) — ADR 0021 ───────────────


class MyGiftItemFull(BaseModel):
    """Gift the current user has sent — full payload.

    Used for gifts that either post-date the user's account creation, or pre-
    date it but the user opted into showing their pre-registration history.
    """

    id: int
    ceremony_id: int
    ceremony_title: str
    ceremony_host_name: str
    amount: int
    commission_amount: int
    total_paid: int
    honoree_name: str
    is_proxy_gift: bool
    status: str
    paid_at: datetime | None
    refunded_at: datetime | None
    created_at: datetime
    is_redacted: Literal[False] = False

    model_config = ConfigDict(extra="ignore")


class MyGiftItemRedacted(BaseModel):
    """Pre-registration gift the user has not opted into showing.

    Server never returns any field other than ``id`` (opaque, for React key)
    and the ``is_redacted`` discriminator. No date, no amount, no host name.
    """

    id: int
    is_redacted: Literal[True] = True

    model_config = ConfigDict(extra="ignore")


MyGiftItem = MyGiftItemFull | MyGiftItemRedacted


class MyGiftPageOut(BaseModel):
    items: list[MyGiftItemFull | MyGiftItemRedacted]
    total: int
    page: int
    page_size: int

    model_config = ConfigDict(from_attributes=True)


# ─────────────── Gift receipt (payer-facing) ───────────────


class GiftReceiptOut(BaseModel):
    """Receipt data shown to the payer after a successful payment.

    Only fields the payer needs — no internal IDs beyond gift_id, no raw phone
    numbers, no host bank details. ceremony_type_code drives the theme on the
    receipt page (festive vs somber).
    """

    gift_id: int
    ceremony_title: str
    ceremony_type_code: str
    event_date: date
    host_name: str
    payer_name: str
    honoree_name: str
    is_proxy_gift: bool
    amount: int  # Rials
    total_paid: int  # Rials (amount + commission)
    paid_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ─────────────── Payment-group summary (payer-facing, post-payment) ───────────────


class GiftPaymentSummaryItem(BaseModel):
    """One contributor line on the post-payment summary."""

    gift_id: int
    honoree_name: str
    is_proxy_gift: bool
    amount: int  # Rials — this contributor's own share, commission excluded

    model_config = ConfigDict(from_attributes=True)


class GiftPaymentSummaryOut(BaseModel):
    """Everything the post-payment summary screen restates back to the payer.

    Scoped to a payment GROUP, not a single gift: one multi-honoree initiate
    creates N sibling Gift rows sharing one PaymentTransaction, and the guest
    paid for all of them in one go — so the screen must list all of them and
    total them, or the numbers won't match the amount that left their card.

    Money is Rials throughout (the frontend converts to Toman for display).
    Copy is NOT in this payload: every sentence on that screen is admin-editable
    site_content, fetched through the normal i18n override path.
    """

    ceremony_title: str
    ceremony_short_code: str | None
    ceremony_type_code: str
    ceremony_type_name_fa: str
    host_name: str | None
    items: list[GiftPaymentSummaryItem]
    gift_count: int
    total_amount: int  # Σ item amounts — the «جمع کل همیاری» figure
    total_commission: int
    total_paid: int  # Σ (amount + commission) — what actually left the card
    # Gateway reference for support lookups («کد پیگیری»). Falls back to the
    # payment_transaction_id when the gateway returned no reference, and is
    # None for host-recorded cash gifts (no gateway involved at all).
    tracking_code: str | None
    paid_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


# ─────────────── Guest config (public, no-auth) ───────────────


class CommissionRuleOut(BaseModel):
    """How the platform commission is priced right now (public — it is the fee
    the guest is about to pay, so hiding it would be worse than showing it).

    ``mode='simple'`` is fully described by these numbers, so the UI can explain
    the fee ("۵۰۰ تومان + ۲٪"). ``mode='formula'`` means an admin expression
    decides, and only ``POST /gifts/quote`` can produce the real figure.
    """

    mode: str
    fixed_rial: int
    percent: float
    min_rial: int
    max_rial: int  # 0 = no ceiling


class GiftQuoteLineIn(BaseModel):
    """One prospective gift row to be priced.

    ``is_proxy_gift`` mirrors what initiate will record (False for the payer's
    own row, True for every other honoree). It is carried through because a
    formula-mode rule may price proxy gifts differently; under the default
    simple rule it has no effect. A client that lies about it only misleads its
    own summary — initiate re-derives the flag server-side before charging.
    """

    amount_rial: int = Field(gt=0)
    is_proxy_gift: bool = False


class GiftQuoteIn(BaseModel):
    """Amounts the guest has entered, for an exact pre-payment price."""

    ceremony_code: str = Field(min_length=1, max_length=32)
    lines: list[GiftQuoteLineIn] = Field(min_length=1, max_length=MAX_HONOREES_PER_SUBMISSION)


class GiftQuoteLine(BaseModel):
    amount_rial: int
    commission_rial: int
    total_rial: int


class GiftQuoteOut(BaseModel):
    """Exactly what the payer will be charged if they submit these amounts.

    Produced by the same resolver as ``svc_initiate_gift``, so the summary the
    guest reads and the amount sent to the gateway cannot disagree.
    """

    lines: list[GiftQuoteLine]
    total_amount_rial: int
    total_commission_rial: int
    grand_total_rial: int


class GiftConfigOut(BaseModel):
    """Public configuration values the ceremony page needs before the user acts.

    All monetary values are in Rials so the frontend can apply any
    display conversion (Toman = Rial // 10). Fallback values in the
    frontend match the _DEFAULTS seeds in system_setting/service.py so
    the UI is always consistent even while the query is loading.
    """

    gift_min_rial: int
    gift_max_rial: int
    # The commission for a gift of exactly ``gift_min_rial`` — a concrete number
    # the UI can show before the guest has typed an amount. It is NOT the price
    # of every gift: under a percentage rule the commission grows with the
    # amount, so the figure shown next to a real amount must come from
    # ``POST /gifts/quote`` (same resolver as the charge), never from here.
    commission_rial: int
    commission: CommissionRuleOut
    otp_expiry_seconds: int
    ceremony_confirmation_message: str
    # Guest confirmation screen copy — all admin-editable (tier 1) because it is
    # legal-adjacent wording that must change without a deploy.
    confirmation_intro: str
    # May contain the literal token ``{disclaimer}``, which the client renders as
    # the "سلب مسئولیت" link. Absent token ⇒ client appends the link instead, so
    # an admin edit can never make the disclaimer unreachable.
    acknowledgement_text: str
    disclaimer_text: str
    # Post-payment result screen copy — admin-editable (tier 1) so festive/somber
    # wording can be tuned without a deploy.
    result_festive_title: str
    result_festive_body: str
    result_somber_title: str
    result_somber_body: str
    result_failure_title: str
    result_failure_hint: str
