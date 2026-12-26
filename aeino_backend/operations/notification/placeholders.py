"""Catalogue of the ``{placeholder}`` tokens admins may use in templates.

This is the single source of truth behind three consumers:

* the admin panel's placeholder reference table (3 columns: name / which
  triggers accept it / what value it is an alias for),
* the sample values the template preview renders with — per ceremony type, see
  :func:`preview_samples`,
* the trigger dropdown on the template create form.

Keeping it here — beside ``templates.py`` and the render-context builders in
``service.py`` — is deliberate: a developer adding a key to one of those
contexts sees this file in the same directory and updates it in the same
change. A placeholder missing from this catalogue still renders correctly at
dispatch time, but the admin has no way to discover it and the preview shows
``{?key?}`` for it, so an omission is a documentation bug, not a runtime one.

Three render contexts exist today; every placeholder belongs to exactly one:

``gift``       — built by ``_build_render_context`` from the Gift row + its
                 ceremony. Feeds the gift_paid / gift_failed / gift_refunded
                 triggers.
``settlement`` — built by ``_svc_dispatch_settlement_host_sms`` from the
                 Settlement row. Feeds the settlement_* triggers.
``lifecycle``  — built by ``svc_render_lifecycle_message`` from the host User
                 row + the Ceremony row. Feeds the ceremony.* triggers.
"""

from dataclasses import dataclass, field

from .templates import (
    CEREMONY_TYPE_FUNERAL,
    TRIGGER_CEREMONY_PUBLISHED_HOST,
    TRIGGER_GIFT_FAILED_PAYER,
    TRIGGER_GIFT_REFUNDED_PAYER,
    TRIGGER_HONOREE,
    TRIGGER_HOST,
    TRIGGER_INVITATION_GUEST,
    TRIGGER_INVITATION_OFFER_HOST,
    TRIGGER_PAYER,
    TRIGGER_REGISTRATION_START_HOST,
    TRIGGER_SETTLEMENT_FAILED_HOST,
    TRIGGER_SETTLEMENT_PAID_HOST,
)

# Every trigger an admin may write a MessageTemplate row for, in the order the
# create-form dropdown should list them. Drives both the dropdown and the
# "used in" column of the reference table.
ADMIN_EDITABLE_TRIGGERS: tuple[str, ...] = (
    TRIGGER_PAYER,
    TRIGGER_HOST,
    TRIGGER_HONOREE,
    TRIGGER_GIFT_FAILED_PAYER,
    TRIGGER_GIFT_REFUNDED_PAYER,
    TRIGGER_SETTLEMENT_PAID_HOST,
    TRIGGER_SETTLEMENT_FAILED_HOST,
    TRIGGER_REGISTRATION_START_HOST,
    TRIGGER_CEREMONY_PUBLISHED_HOST,
    TRIGGER_INVITATION_OFFER_HOST,
    TRIGGER_INVITATION_GUEST,
)

_GIFT_TRIGGERS: tuple[str, ...] = (
    TRIGGER_PAYER,
    TRIGGER_HOST,
    TRIGGER_HONOREE,
    TRIGGER_GIFT_FAILED_PAYER,
    TRIGGER_GIFT_REFUNDED_PAYER,
)

_SETTLEMENT_TRIGGERS: tuple[str, ...] = (
    TRIGGER_SETTLEMENT_PAID_HOST,
    TRIGGER_SETTLEMENT_FAILED_HOST,
)

_LIFECYCLE_TRIGGERS: tuple[str, ...] = (
    TRIGGER_REGISTRATION_START_HOST,
    TRIGGER_CEREMONY_PUBLISHED_HOST,
    TRIGGER_INVITATION_OFFER_HOST,
)

# The guest invitation is its own render context (ADR 0035): it is the only
# body built per-recipient, so it is the only one that can carry {guest_name}.
_INVITATION_TRIGGERS: tuple[str, ...] = (TRIGGER_INVITATION_GUEST,)


@dataclass(frozen=True)
class Placeholder:
    """One ``{token}`` an admin may write into a template body.

    ``source`` answers "this is an alias of what?" in Persian — the DB column
    or derivation the value actually comes from, so an admin can predict what
    will land in the message without reading the code.

    ``sample`` is the value the preview substitutes. Four of these tokens do
    not have one value: a ceremony's name, its host and its principal
    characters all read differently at a wedding than at a ترحیم, so those carry
    ``samples_by_type`` overrides keyed by ``CeremonyType.code``. Without them
    the preview of a *funeral* template rendered «عروسی علی و سارا» into the
    body — the one word that must never appear in a mourning message, shown to
    the admin as if it were what the family would receive.

    ``sample`` itself stays the wedding cast: it is only reached when the
    caller names no ceremony type at all, which the panel never does.
    """

    name: str
    triggers: tuple[str, ...]
    source: str
    sample: str
    #: Per-ceremony-type sample overrides, keyed by ``CeremonyType.code``.
    #: A code that is absent falls back to ``sample``.
    samples_by_type: dict[str, str] = field(default_factory=dict)


PLACEHOLDERS: tuple[Placeholder, ...] = (
    Placeholder(
        name="host_name",
        triggers=_GIFT_TRIGGERS + _SETTLEMENT_TRIGGERS + _LIFECYCLE_TRIGGERS + _INVITATION_TRIGGERS,
        source="نام کامل میزبان مراسم — «User.full_name» صاحب مجلس",
        sample="علی محمدی",
        # A funeral's host is a survivor of the deceased, so the sample shares
        # the family name of the sample متوفی — otherwise the preview reads as
        # a message sent to an unrelated stranger.
        samples_by_type={CEREMONY_TYPE_FUNERAL: "حمید کریمی"},
    ),
    Placeholder(
        name="host_honorific",
        triggers=_LIFECYCLE_TRIGGERS,
        source=(
            "پیشوند احترامی میزبان — فعلاً مقدار ثابت «جناب آقای/سرکار خانم»، "
            "چون جنسیت در پروفایل ذخیره نمی‌شود"
        ),
        sample="جناب آقای/سرکار خانم",
    ),
    Placeholder(
        name="ceremony_title",
        triggers=_GIFT_TRIGGERS + _SETTLEMENT_TRIGGERS + _LIFECYCLE_TRIGGERS + _INVITATION_TRIGGERS,
        source="نام مراسم — ساخته‌شده از نوع مراسم و نام شخصیت‌های اصلی",
        # Both samples follow `ceremony_display_name`: «{نوع} {اصلی} و {فرعی}».
        # A funeral has one principal character, so it has no « و » half.
        sample="عروسی سارا رضایی و علی محمدی",
        samples_by_type={CEREMONY_TYPE_FUNERAL: "ترحیم حسن کریمی"},
    ),
    Placeholder(
        name="short_code",
        triggers=_GIFT_TRIGGERS + _LIFECYCLE_TRIGGERS + _INVITATION_TRIGGERS,
        source="کد کوتاه مراسم برای ورود دستی — «Ceremony.short_code»",
        sample="AB12CD",
    ),
    Placeholder(
        name="ceremony_url",
        triggers=_LIFECYCLE_TRIGGERS + _INVITATION_TRIGGERS,
        source="لینک عمومی مراسم — از «Ceremony.short_code» ساخته می‌شود",
        sample="https://aeino.ir/ceremony/AB12CD",
    ),
    Placeholder(
        name="amount_toman",
        triggers=_GIFT_TRIGGERS + _SETTLEMENT_TRIGGERS,
        source=(
            "مبلغ به تومان با ارقام فارسی و جداکنندهٔ هزارگان — در تریگرهای هدیه "
            "«Gift.amount» و در تریگرهای تسویه «Settlement.amount»، تقسیم بر ۱۰ "
            "(ریال ← تومان)"
        ),
        sample="۵۰۰٬۰۰۰",
    ),
    Placeholder(
        name="payer_name",
        triggers=_GIFT_TRIGGERS,
        source=(
            "نام پرداخت‌کننده — «Gift.payer_name». استثناء: در «gift_paid.host» "
            "عمداً نام ذی‌نفع رندر می‌شود تا میزبان متوجه نشود این هدیه «پرداخت بجای دیگران» بوده است"
        ),
        sample="رضا احمدی",
    ),
    Placeholder(
        name="honoree_name",
        triggers=_GIFT_TRIGGERS,
        source="نام کسی که هدیه به نامش ثبت شده — «Gift.honoree_name»",
        # A proxy gift: رضا pays, the gift is recorded for his relative مهدی.
        # Deliberately distinct from every principal character above, so the
        # preview shows which name lands where.
        sample="مهدی احمدی",
    ),
    Placeholder(
        name="couple_names",
        triggers=(TRIGGER_CEREMONY_PUBLISHED_HOST,),
        source=(
            "نام زوج — «Ceremony.beneficiary_primary_name» و "
            "«beneficiary_secondary_name» با «و» به هم چسبیده. برای عروسی نوشته "
            "شده؛ در ترحیم که ذی‌نفع دوم ندارد، فقط نام متوفی رندر می‌شود"
        ),
        sample="سارا رضایی و علی محمدی",
        samples_by_type={CEREMONY_TYPE_FUNERAL: "حسن کریمی"},
    ),
    Placeholder(
        name="deceased_family_name",
        triggers=(TRIGGER_CEREMONY_PUBLISHED_HOST,),
        source=(
            "نام خانوادگی متوفی — آخرین بخشِ «Ceremony.beneficiary_primary_name». "
            "برای ترحیم نوشته شده؛ در عروسی نام خانوادگی ذی‌نفع اول (عروس) رندر می‌شود"
        ),
        sample="رضایی",
        samples_by_type={CEREMONY_TYPE_FUNERAL: "کریمی"},
    ),
    Placeholder(
        name="failure_reason",
        triggers=(TRIGGER_SETTLEMENT_FAILED_HOST,),
        source="علت ناموفق‌بودن تسویه که ادمین ثبت کرده — «Settlement.failure_reason»",
        sample="شبای مقصد نامعتبر است",
    ),
    Placeholder(
        name="guest_name",
        triggers=_INVITATION_TRIGGERS,
        source=(
            "نام مخاطب از فهرست مهمانان — «InvitationRecipient.full_name». تنها "
            "جایگزینی است که در لحظهٔ ارسال انجام می‌شود، نه در لحظهٔ تأیید میزبان"
        ),
        # Long on purpose: the length check must pass for the worst real name,
        # not for a two-syllable one. The host's own review screen goes further
        # and substitutes the longest name actually on their list.
        sample="محمدرضا حسینی\u200cنژاد",
    ),
    Placeholder(
        name="aeino_url",
        triggers=_GIFT_TRIGGERS + _SETTLEMENT_TRIGGERS,
        source="آدرس پایهٔ سایت — از تنظیمات محیط «FRONTEND_BASE_URL»",
        sample="https://aeino.ir",
    ),
)


def preview_samples(ceremony_type_code: str | None = None) -> dict[str, str]:
    """Sample values the template preview renders with, for one ceremony type.

    Derived from the catalogue above so the preview can never offer a token the
    reference table doesn't list, or miss one it does.

    ``ceremony_type_code`` is the ``CeremonyType.code`` the template is scoped
    to. Passing it is what keeps a ترحیم template from previewing as a wedding:
    the tone of a body is chosen per type, so the data it is rendered against
    has to be too. ``None`` — a caller that names no type — falls back to the
    wedding cast, which is the only case where the old behaviour survives.
    """
    return {p.name: p.samples_by_type.get(ceremony_type_code or "", p.sample) for p in PLACEHOLDERS}


#: The wedding cast, for a caller that names no ceremony type.
PREVIEW_SAMPLES: dict[str, str] = preview_samples()
