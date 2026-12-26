"""Fallback templates — the last layer if no DB row matches.

The runtime selection cascade is:
    MessageTemplate(ceremony_type, trigger) > MessageTemplate(NULL, trigger)
                                            > THIS FILE

Every layer is admin-owned. Neither hosts nor guests can supply message
text — the admin panel (/api/admin/message-templates) is the only author.

Bodies use ``str.format`` placeholders. Unknown placeholders render as
``{?key?}`` and log a warning — never raise — see svc_render_body.

Two families of triggers live here:

* **Gift-paid SMS** (``gift_paid.*``) — fired inline from the gift module
  after a payment is verified. Three recipients per gift: payer, host,
  honoree (proxy gifts only).
* **Ceremony lifecycle messages** (``ceremony.*``) — fired by the
  registration wizard. ``registration_start.host`` is an in-app banner
  shown when the host enters the wizard. ``published.host`` is sent both
  as SMS and as an in-app confirmation when the setup-fee transaction
  verifies. ``invitation_offer.host`` is an in-app prompt offered to the
  host after publication asking whether to send digital invites through
  Aeino's SMS infrastructure.
"""

# ─────────────── Trigger codes ───────────────

# Gift-paid (SMS to three recipients) — admin-editable via MessageTemplate rows.
TRIGGER_PAYER = "gift_paid.payer"
TRIGGER_HOST = "gift_paid.host"
TRIGGER_HONOREE = "gift_paid.honoree"

# Ceremony lifecycle messages (admin-editable).
TRIGGER_REGISTRATION_START_HOST = "ceremony.registration_start.host"
TRIGGER_CEREMONY_PUBLISHED_HOST = "ceremony.published.host"
TRIGGER_INVITATION_OFFER_HOST = "ceremony.invitation_offer.host"

# System-level event triggers — dispatched programmatically.
# Admins can set type-specific bodies via MessageTemplate rows in the DB.
TRIGGER_GIFT_FAILED_PAYER = "gift_failed.payer"
TRIGGER_GIFT_REFUNDED_PAYER = "gift_refunded.payer"

# Settlement status triggers — dispatched from admin/settlement_mgmt when an
# admin marks a withdrawal paid or failed. Recipient is always the host (an
# app user), so these also get an Expo push supplement. Admin-editable via
# MessageTemplate rows.
TRIGGER_SETTLEMENT_PAID_HOST = "settlement_paid.host"
TRIGGER_SETTLEMENT_FAILED_HOST = "settlement_failed.host"

# The guest invitation itself (ADR 0035). The only trigger whose recipient is
# neither the host nor a payer, and the only one sent in bulk — which is why it
# is the only one under a length ceiling (`invitation.max_body_length`) and the
# only one whose dispatch is driven by its own scheduler job rather than inline.
TRIGGER_INVITATION_GUEST = "invitation.guest"

# Lifecycle triggers — admin-editable through /api/admin/message-templates and
# fetchable (read-only) through /api/notifications/rendered-message.
ALL_LIFECYCLE_TRIGGERS = (
    TRIGGER_REGISTRATION_START_HOST,
    TRIGGER_CEREMONY_PUBLISHED_HOST,
    TRIGGER_INVITATION_OFFER_HOST,
)


# Last-resort Persian templates. Keep concise for SMS triggers — Iranian SMS
# gateways charge per 70-char segment for Persian (UCS-2). In-app lifecycle
# messages can be longer (no per-segment cost).
FALLBACK_TEMPLATES: dict[str, str] = {
    # ── Gift-paid SMS ─────────────────────────────────────────────────────────
    TRIGGER_PAYER: (
        "{payer_name} عزیز، هدیه {amount_toman} تومانی شما به مراسم «{ceremony_title}» با موفقیت ثبت شد. "  # noqa: E501
        "آیینو"
    ),
    TRIGGER_HOST: (
        "{host_name} عزیز، {payer_name} هدیه‌ای به مبلغ {amount_toman} تومان "
        "به مراسم «{ceremony_title}» شما واریز کرد. آیینو"
    ),
    TRIGGER_HONOREE: (
        "{honoree_name} عزیز، {payer_name} از طرف شما هدیه‌ای به مبلغ {amount_toman} تومان "
        "به مراسم «{ceremony_title}» تقدیم کرد. آیینو"
    ),
    # ── Ceremony lifecycle — generic fallbacks ────────────────────────────────
    TRIGGER_REGISTRATION_START_HOST: (
        "میزبان گرامی، {host_honorific} {host_name}، جهت حفظ امنیت کامل تراکنش‌های مالی و "
        "تضمین واریز هدایا به حساب شخص شما، طبق قوانین بانکی کشور، ضروری است "
        "اطلاعات هویتی، ارتباطی (شماره همراه) و شماره شبای وارد شده متعلق به یک "
        "فرد باشد. این دقتِ سیستم، تضمین‌کننده امنیت کیف پول شما در آیینو است."
    ),
    # Generic published fallback — used only if neither wedding nor funeral
    # type-specific template is seeded. The real bodies live in
    # TYPE_SPECIFIC_TEMPLATES below.
    TRIGGER_CEREMONY_PUBLISHED_HOST: (
        "میزبان گرامی، درگاه اختصاصیِ مراسم «{ceremony_title}» در آیینو فعال شد. "
        "شناسه مراسم: {short_code}\n"
        "لینک: {ceremony_url}"
    ),
    TRIGGER_INVITATION_OFFER_HOST: (
        "مایلید اطلاع‌رسانی به مهمانان را هم به آیینو بسپارید؟ با این سرویس، "
        "پیامکِ دعوتِ اختصاصی (شامل لینک مستقیم و کد مراسم) به نام شما برای لیست "
        "شماره‌هایتان ارسال می‌شود تا عزیزان‌تان تنها با یک کلیک در کنارتان باشند."
    ),
    # ── Gift-failed SMS (payer only) ──────────────────────────────────────────
    TRIGGER_GIFT_FAILED_PAYER: (
        "{payer_name} عزیز، پرداخت شما برای مراسم «{ceremony_title}» ناموفق بود. "
        "در صورت کسر وجه، ظرف ۷۲ ساعت عودت می‌گردد. آیینو"
    ),
    # ── Gift-refunded SMS (payer only) ────────────────────────────────────────
    TRIGGER_GIFT_REFUNDED_PAYER: (
        "{payer_name} عزیز، هدیه {amount_toman} تومانی شما برای مراسم «{ceremony_title}» "
        "مسترد شد. وجه ظرف ۷۲ ساعت به حسابتان باز می‌گردد. آیینو"
    ),
    # ── Settlement paid SMS (host only) ───────────────────────────────────────
    TRIGGER_SETTLEMENT_PAID_HOST: (
        "{host_name} عزیز، مبلغ {amount_toman} تومان بابت تسویه هدایای مراسم "
        "«{ceremony_title}» به حساب شما واریز شد. آیینو"
    ),
    # ── Settlement failed SMS (host only) ─────────────────────────────────────
    TRIGGER_SETTLEMENT_FAILED_HOST: (
        "{host_name} عزیز، درخواست تسویه هدایای مراسم «{ceremony_title}» ناموفق بود. "
        "علت: {failure_reason} — لطفاً دوباره تلاش کنید یا با پشتیبانی تماس بگیرید. آیینو"
    ),
    # ── Guest invitation SMS ──────────────────────────────────────────────────
    # Written to the 70-character ceiling (`invitation.max_body_length`) with a
    # real guest name and a real link substituted, which is most of the budget.
    # The generic body drops {guest_name} for exactly that reason; the two
    # type-specific bodies below keep it and are what actually ships.
    TRIGGER_INVITATION_GUEST: "دعوتید به {ceremony_title}\n{ceremony_url}",
}


# ─────────────── Ceremony type codes ───────────────

# `CeremonyType.code` for the two rows phase 1 is locked to (ADR 0027, seeded by
# migrate.py). Named here because the keys of TYPE_SPECIFIC_TEMPLATES below —
# and the per-type preview samples in placeholders.py — must be exactly these
# strings; a typo in either is otherwise a silent no-match.
CEREMONY_TYPE_WEDDING = "wedding"
CEREMONY_TYPE_FUNERAL = "funeral"

ALL_CEREMONY_TYPE_CODES: tuple[str, ...] = (CEREMONY_TYPE_WEDDING, CEREMONY_TYPE_FUNERAL)


# Type-specific overrides — these become the seeded MessageTemplate rows.
# Keyed by (ceremony_type_code, trigger_code).
TYPE_SPECIFIC_TEMPLATES: dict[tuple[str, str], str] = {
    # ── Gift-paid — funeral tone ─────────────────────────────────────────────
    (CEREMONY_TYPE_FUNERAL, TRIGGER_PAYER): (
        "{payer_name} عزیز، یادبود شما به مبلغ {amount_toman} تومان "
        "در مراسم «{ceremony_title}» ثبت شد. خداوند رحمت کند. آیینو"
    ),
    (CEREMONY_TYPE_FUNERAL, TRIGGER_HOST): (
        "{host_name} عزیز، از طرف {payer_name} هدیه‌ای به مبلغ {amount_toman} تومان "
        "به یاد عزیز سفرکرده‌تان در مراسم «{ceremony_title}» تقدیم شد. آیینو"
    ),
    (CEREMONY_TYPE_FUNERAL, TRIGGER_HONOREE): (
        "{honoree_name} عزیز، {payer_name} به یاد شما هدیه‌ای به مبلغ {amount_toman} تومان "
        "در مراسم «{ceremony_title}» تقدیم کرد. آیینو"
    ),
    # ── Gift-paid — wedding tone ─────────────────────────────────────────────
    (CEREMONY_TYPE_WEDDING, TRIGGER_PAYER): (
        "{payer_name} عزیز، هدیه {amount_toman} تومانی شما برای مراسم «{ceremony_title}» "
        "با موفقیت ثبت شد. آیینو"
    ),
    (CEREMONY_TYPE_WEDDING, TRIGGER_HOST): (
        "{host_name} عزیز، {payer_name} هدیه‌ای به مبلغ {amount_toman} تومان "
        "برای مراسم «{ceremony_title}» تقدیم کرد. تبریک! آیینو"
    ),
    (CEREMONY_TYPE_WEDDING, TRIGGER_HONOREE): (
        "{honoree_name} عزیز، {payer_name} از طرف شما هدیه‌ای به مبلغ {amount_toman} تومان "
        "برای مراسم «{ceremony_title}» تقدیم کرد. آیینو"
    ),
    # ── Ceremony published — final confirmation, per type ────────────────────
    (CEREMONY_TYPE_FUNERAL, TRIGGER_CEREMONY_PUBLISHED_HOST): (
        "خانواده محترم {deceased_family_name}\n"
        "صفحه یادبود و درگاه تقدیمِ هدایای خیریه و ابراز همدردی، به نام عزیزِ "
        "سفرکرده فعال شد.\n"
        "شناسه مراسم: {short_code}\n"
        "لینک: {ceremony_url}"
    ),
    (CEREMONY_TYPE_WEDDING, TRIGGER_CEREMONY_PUBLISHED_HOST): (
        "میزبانان گرامی، {couple_names}\n"
        "درگاه اختصاصیِ تقدیم هدایایِ شادباش و یادمانِ این پیوند فرخنده ایجاد گردید.\n"
        "شناسه مراسم: {short_code}\n"
        "لینک: {ceremony_url}"
    ),
    # ── Gift-failed — per ceremony type ──────────────────────────────────────
    (CEREMONY_TYPE_FUNERAL, TRIGGER_GIFT_FAILED_PAYER): (
        "{payer_name} عزیز، پرداخت یادبود شما برای مراسم «{ceremony_title}» ناموفق بود. "
        "در صورت کسر وجه، ظرف ۷۲ ساعت عودت می‌گردد. آیینو"
    ),
    (CEREMONY_TYPE_WEDDING, TRIGGER_GIFT_FAILED_PAYER): (
        "{payer_name} عزیز، پرداخت شما برای مراسم «{ceremony_title}» ناموفق بود. "
        "لطفاً دوباره تلاش کنید. آیینو"
    ),
    # ── Gift-refunded — per ceremony type ────────────────────────────────────
    (CEREMONY_TYPE_FUNERAL, TRIGGER_GIFT_REFUNDED_PAYER): (
        "{payer_name} عزیز، مبلغ {amount_toman} تومانی شما از مراسم «{ceremony_title}» "
        "بازگردانده شد. آیینو"
    ),
    (CEREMONY_TYPE_WEDDING, TRIGGER_GIFT_REFUNDED_PAYER): (
        "{payer_name} عزیز، هدیه {amount_toman} تومانی شما برای مراسم «{ceremony_title}» "
        "مسترد شد. وجه ظرف ۷۲ ساعت به حساب باز می‌گردد. آیینو"
    ),
    # ── Guest invitation — per ceremony type ─────────────────────────────────
    # These two are the tightest bodies in the file: the link alone is ~25 of
    # the 70 available characters and the ceremony title is variable, so the
    # wording is pared to what a guest actually needs — who is inviting them and
    # where to go. Neither says «پرداخت»: a guest is invited, not billed.
    (CEREMONY_TYPE_FUNERAL, TRIGGER_INVITATION_GUEST): (
        "{guest_name} عزیز، {ceremony_title}\n{ceremony_url}"
    ),
    (CEREMONY_TYPE_WEDDING, TRIGGER_INVITATION_GUEST): (
        "{guest_name} عزیز، دعوتید به {ceremony_title}\n{ceremony_url}"
    ),
}


# ─────────────── What each trigger is for ───────────────

# An admin editing a body needs to know what they are editing: when it fires,
# who receives it, and — the one that actually surprises people — whether it is
# an SMS at all. Three of these never reach a phone: they are texts the app
# renders in place (`ceremony.registration_start.host` and
# `ceremony.invitation_offer.host` have no dispatch site anywhere in the
# backend; the front-end fetches them from /api/notifications/rendered-message).
# Wording one of those like an SMS is a mistake nothing else would catch.
#
# Kept beside the trigger constants on purpose: a developer adding a trigger
# sees the gap in the same file. The catalogue is served to the admin panel, so
# an entry missing here shows the bare code — visibly incomplete, not silently
# wrong.

CHANNEL_SMS = "sms"
CHANNEL_IN_APP = "in_app"
CHANNEL_SMS_AND_IN_APP = "sms_in_app"
CHANNEL_SMS_AND_PUSH = "sms_push"


TRIGGER_DOCS: dict[str, dict[str, str]] = {
    TRIGGER_PAYER: {
        "channel": CHANNEL_SMS,
        "recipient": "پرداخت‌کننده هدیه",
        "when": "بلافاصله پس از تأیید موفق پرداخت هدیه توسط درگاه.",
    },
    TRIGGER_HOST: {
        "channel": CHANNEL_SMS,
        "recipient": "میزبان مراسم",
        "when": (
            "بلافاصله پس از تأیید موفق پرداخت هدیه — به ازای هر هدیه یک پیامک. "
            "در متن این پیامک، «{payer_name}» نامِ کسی است که هدیه به نامش ثبت شده."
        ),
    },
    TRIGGER_HONOREE: {
        "channel": CHANNEL_SMS,
        "recipient": "شخصی که هدیه به نام او تقدیم شده",
        "when": (
            "پس از تأیید پرداخت، و فقط وقتی هدیه از نوع «پرداخت بجای دیگران» باشد "
            "و برای آن شخص شماره همراهی ثبت شده باشد. در هدیهٔ شخصی ارسال نمی‌شود."
        ),
    },
    TRIGGER_GIFT_FAILED_PAYER: {
        "channel": CHANNEL_SMS,
        "recipient": "پرداخت‌کننده هدیه",
        "when": "وقتی درگاه پرداخت را ناموفق اعلام کند.",
    },
    TRIGGER_GIFT_REFUNDED_PAYER: {
        "channel": CHANNEL_SMS,
        "recipient": "پرداخت‌کننده هدیه",
        "when": "وقتی ادمین هدیه‌ای را عودت دهد.",
    },
    TRIGGER_REGISTRATION_START_HOST: {
        "channel": CHANNEL_IN_APP,
        "recipient": "میزبان، داخل خودِ سامانه",
        "when": (
            "پیامک نیست. متنی است که در گام نخست ثبت مراسم، بالای فرم احراز هویت "
            "به میزبان نمایش داده می‌شود."
        ),
    },
    TRIGGER_CEREMONY_PUBLISHED_HOST: {
        "channel": CHANNEL_SMS_AND_IN_APP,
        "recipient": "میزبان مراسم",
        "when": (
            "پس از تأیید پرداخت کارمزد ثبت و انتشار مراسم. هم پیامک ارسال می‌شود و "
            "هم همین متن روی کارت تأییدِ صفحهٔ مراسم نمایش داده می‌شود."
        ),
    },
    TRIGGER_INVITATION_OFFER_HOST: {
        "channel": CHANNEL_IN_APP,
        "recipient": "میزبان، داخل خودِ سامانه",
        "when": (
            "پیامک نیست. متن پیشنهادِ «ارسال دعوت‌نامه» است که پس از انتشار مراسم "
            "روی صفحهٔ مراسم به میزبان نشان داده می‌شود."
        ),
    },
    TRIGGER_SETTLEMENT_PAID_HOST: {
        "channel": CHANNEL_SMS_AND_PUSH,
        "recipient": "میزبان مراسم",
        "when": (
            "وقتی ادمین درخواست برداشت را «پرداخت‌شده» علامت بزند. اگر میزبان اپ "
            "موبایل را نصب کرده باشد، نوتیفیکیشن هم دریافت می‌کند."
        ),
    },
    TRIGGER_SETTLEMENT_FAILED_HOST: {
        "channel": CHANNEL_SMS_AND_PUSH,
        "recipient": "میزبان مراسم",
        "when": (
            "وقتی ادمین درخواست برداشت را «ناموفق» علامت بزند. اگر میزبان اپ موبایل "
            "را نصب کرده باشد، نوتیفیکیشن هم دریافت می‌کند."
        ),
    },
    TRIGGER_INVITATION_GUEST: {
        "channel": CHANNEL_SMS,
        "recipient": "مهمانانِ فهرست دعوت‌نامه — نه میزبان",
        "when": (
            "پس از آنکه میزبان متن همین قالب را تأیید و هزینهٔ ارسال را پرداخت کند، "
            "برای تک‌تک مخاطبانِ فهرست مهمانان ارسال می‌شود. تنها قالبی است که "
            "گروهی فرستاده می‌شود، و تنها قالبی که سقف طول دارد: متنِ render‌شده "
            "نباید از «invitation.max_body_length» (پیش‌فرض ۷۰ نویسه، یک پیامک "
            "فارسی) بلندتر شود، چون هزینهٔ هر نویسهٔ اضافه در تعداد مهمانان ضرب "
            "می‌شود. میزبان متن را فقط می‌بیند و تأیید می‌کند — نمی‌تواند تغییرش دهد."
        ),
    },
}
