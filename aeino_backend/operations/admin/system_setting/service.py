"""Service layer + default seed for system settings."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_delete_settings,
    crud_delete_settings_by_prefix,
    crud_get_setting,
    crud_keys_flagged_open,
    crud_list_settings,
    crud_list_settings_by_prefix,
    crud_set_hidden,
    crud_update_value,
    crud_upsert_setting,
)

# ─────────────── keys withdrawn from the Settings panel ───────────────
#
# Every key below is user-facing COPY whose live source is now the site_content
# store (the admin Content Studio). Nothing reads these rows: both public
# readers — `GET /gifts/config` (gift/service.py) and `GET /content/landing`
# (content/service.py) — resolve their text through `svc_content_value`, which
# queries site_content, not system_settings. So editing them here changes
# nothing on the site, which is worse than not offering the field at all: an
# admin fixes a sentence, sees no effect, and has no way to tell why.
#
# Hidden, not deleted — the rows keep their values so this is reversible by
# flipping the flag. Dropping them is a separate, deliberate migration.
# Every key here MUST have a site_content counterpart, so the string stays
# editable in Content Studio; `test_hidden_keys.py` enforces that invariant.
_SUPERSEDED_BY_CONTENT_STUDIO: frozenset[str] = frozenset(
    {
        # Landing page copy → Content Studio § landing
        "landing.tagline",
        "landing.description",
        "landing.cta_host",
        "landing.cta_guest",
        "landing.cta_guest_desc",
        "landing.modes_title",
        "landing.mode_festive_title",
        "landing.mode_festive_desc",
        "landing.mode_somber_title",
        "landing.mode_somber_desc",
        "landing.how_title",
        "landing.step1_title",
        "landing.step1_desc",
        "landing.step2_title",
        "landing.step2_desc",
        "landing.step3_title",
        "landing.step3_desc",
        "landing.trust_secure",
        "landing.trust_secure_note",
        # Guest confirmation screen copy → Content Studio § ceremony_confirm
        "gift.ceremony_confirmation_message",
        "gift.confirmation_intro",
        "gift.acknowledgement_text",
        "gift.disclaimer_text",
        # Post-payment result screen copy → Content Studio § gift_result
        "gift.result_festive_title",
        "gift.result_festive_body",
        "gift.result_somber_title",
        "gift.result_somber_body",
        "gift.result_failure_title",
        "gift.result_failure_hint",
    }
)

# ────────── keys RETIRED: superseded by the agreement_documents store ──────────
#
# The hosting agreement and the privacy policy are versioned documents now
# (ADR 0026): every version is an immutable row in ``agreement_documents``, one
# per document_key is ``published`` (= active), and the host's acceptance pins
# the exact row by FK + sha256. Nothing reads these SYSTEM_SETTING rows any more:
#
#   * ``legal.text_<version>`` — the agreement body used to live here. Both
#     serving paths (``GET /api/ceremonies/legal_terms`` and
#     ``GET /api/legal/privacy_policy``) read the published agreement row, so
#     editing this value changed the panel and nothing else.
#   * ``legal.current_version`` — used to name the active text. The version
#     stamped on a ceremony is now ``f"v{AgreementDocument.version_number}"`` of
#     the row that was actually served (registration_v2.py), so this key could
#     only ever disagree with reality.
#
# Unlike the Content Studio set above these are DELETED, not hidden: the copy
# keys stay because site_content holds a live counterpart of each one, whereas a
# legal text has no counterpart to keep in sync — `agreement_documents` is the
# whole record, and it already carries the seeded v1 body verbatim as the
# version's original_file. A leftover hidden row would only be a second, stale
# copy of a legal text, which is the exact confusion this change removes.
#
# Deletion runs from migrate.py, and only AFTER any operator-edited body has been
# carried into `agreement_documents` as a draft (see _migrate_legacy_legal_settings).
_RETIRED_BY_AGREEMENT_DOCUMENTS: frozenset[str] = frozenset({"legal.current_version"})

# ``legal.text_<version>`` grew one row per seeded template, so it is matched by
# prefix rather than by an enumerated set.
_RETIRED_LEGAL_TEXT_PREFIX = "legal.text_"

# ────────── keys RETIRED: replaced by the unified pricing rule ──────────
#
# Each of these was a knob that did not do what its label said:
#
#   * ``commission.fallback_rial`` — labelled "the fee if the formula fails", but
#     it was ALSO the number the guest was shown as the fee. With a percentage
#     formula active the guest saw this value and was charged the formula's. Its
#     value is carried into ``commission.fixed_rial``, which is now both the
#     charged and the displayed fee.
#   * ``commission.formula_code`` — free-text template code. A typo silently
#     priced every gift at the fallback with nothing reporting it. Replaced by
#     ``commission.mode``, a two-value switch; the template code is a constant.
#   * ``refund.auto_threshold_rial`` — the panel seeded and edited this key while
#     the refund service read ``refund.auto_approval_threshold_rial``, which was
#     never seeded. Every operator edit was inert and the hardcoded 5,000,000
#     default applied instead. Its value is carried to the key that is read.
#
# Deleted rather than hidden, for the same reason as the legal texts: a leftover
# row is a second number that disagrees with the live one. The carry-across runs
# first — see migrate._migrate_legacy_pricing_settings.
_RETIRED_BY_PRICING: frozenset[str] = frozenset(
    {
        "commission.fallback_rial",
        "commission.formula_code",
        "refund.auto_threshold_rial",
    }
)

# ────────── keys owned by the admin Pricing card ──────────
#
# Withdrawn from the generic settings table, NOT from the panel: the Pricing card
# on the same Settings page is their editor, and it validates them as one rule
# (a percentage with no ceiling, a min above a max, formula mode with no active
# version). The generic table edits one key per modal with no cross-checks, so
# leaving them there would mean two editors and a rule that can be saved
# half-applied. Same pattern as the Content Studio copy keys.
_OWNED_BY_PRICING_CARD: frozenset[str] = frozenset(
    {
        "commission.mode",
        "commission.fixed_rial",
        "commission.percent",
        "commission.min_rial",
        "commission.max_rial",
        "gift.min_amount_rial",
        "gift.max_amount_rial",
        "refund.auto_approval_threshold_rial",
    }
)

# ────────── keys owned by the admin Invitation Pricing card ──────────
#
# The two keys that decide what a host pays to send guest invitations:
# `per_recipient_fee_rial` is the flat charge per guest, and `max_attempts` is
# the internal retry cap that bounds how many credits one guest may consume.
# Withdrawn from the generic table for the same reason as the gift pricing rule
# — the dedicated card validates them together and its preview shows the operator
# what a real send would cost before they save.
_OWNED_BY_INVITATION_PRICING_CARD: frozenset[str] = frozenset(
    {
        "invitation.per_recipient_fee_rial",
        "invitation.max_attempts",
    }
)

# ────────── keys owned by the admin Theme Config page ──────────
#
# The nine global brand keys. Every one of them is already editable on the Theme
# Config page, which is the only editor that actually enforces what they mean:
#
#   * ``validate_hex_color`` on the seven colours, ``validate_font`` against the
#     font allowlist, ``validate_radius`` on the corner radius. The generic table
#     only checks ``value_type == "string"``, so through it «قرمز» is a valid
#     colour and any typeface at all is a valid font — and ``/api/theme.css``
#     then emits it into a custom property the whole public site reads.
#   * Cache invalidation. The theme service deletes ``theme:css`` on every
#     successful PATCH; ``svc_update_setting`` knows nothing about that key, so
#     an edit made here did not reach the served CSS until the 60-second TTL
#     expired — long enough to read as "the setting does not work".
#
# The 34 ``theme.palette.*`` rows were already seeded hidden for exactly this
# reason (see ``theme/service.py``); these nine were simply missed, because they
# come from ``_DEFAULTS`` here rather than from the theme module's own seed.
_OWNED_BY_THEME_CONFIG: frozenset[str] = frozenset(
    {
        "theme.color_primary",
        "theme.color_primary_fg",
        "theme.color_accent",
        "theme.color_bg",
        "theme.color_surface",
        "theme.color_border",
        "theme.color_text",
        "theme.font_body",
        "theme.radius",
    }
)


# Keys only a super_admin may READ, regardless of the row's is_super_admin_only
# flag. The risk.* rows are the cut-offs that decide when a payer is reported
# or suspended (operations/admin/suspicious_profile); an admin who can see them
# can coach activity to stay just under them. Matched by prefix so a new risk
# key is withheld from the day it is added, before anyone remembers to flag it.
_SUPER_ADMIN_READ_PREFIXES: tuple[str, ...] = ("risk.",)


def is_super_admin_read_key(key: str) -> bool:
    """True for a key whose value only a super_admin may read, on any read path
    (the settings list here, the audit log's record of an update)."""
    return key.startswith(_SUPER_ADMIN_READ_PREFIXES)


async def svc_keys_readable_by_any_admin(db: AsyncSession, keys: list[str]) -> set[str]:
    """The subset of ``keys`` a plain admin may read: the row exists, is flagged
    ``is_super_admin_only = false`` and is not under a super-admin read prefix.
    Same rule as :func:`svc_list_settings`, so a key missing from the table is
    withheld (fail-closed)."""
    candidates = [k for k in keys if not is_super_admin_read_key(k)]
    return await crud_keys_flagged_open(db, candidates)


async def svc_list_settings(db: AsyncSession, *, is_super_admin: bool) -> list[dict[str, Any]]:
    """The settings table as the caller may see it.

    A super_admin gets every non-hidden row. Anyone else gets only the rows
    explicitly flagged ``is_super_admin_only = false`` and never a risk.* key —
    a row is withheld unless it was opened up on purpose (fail-closed).
    """
    return await crud_list_settings(
        db,
        include_super_admin_only=is_super_admin,
        super_admin_only_prefixes=_SUPER_ADMIN_READ_PREFIXES,
    )


async def svc_get_setting(db: AsyncSession, key: str) -> Any:
    s = await crud_get_setting(db, key)
    if not s:
        raise app_error(404, ErrorCode.SETTING_NOT_FOUND)
    return s["value"]


async def svc_update_setting(db: AsyncSession, key: str, value: Any) -> None:
    s = await crud_get_setting(db, key)
    if not s:
        raise app_error(404, ErrorCode.SETTING_NOT_FOUND)
    # A hidden key is not part of the editable surface. Reject rather than accept
    # a write nothing will read — a stale admin tab must not be able to record a
    # change the site will never reflect.
    if bool(s.get("is_hidden")):
        raise app_error(404, ErrorCode.SETTING_NOT_FOUND)
    if bool(s.get("is_locked")):
        raise app_error(403, ErrorCode.SETTING_LOCKED)
    _validate_value_type(str(s["value_type"]), value)
    await crud_update_value(db, key, value)


def _validate_value_type(value_type: str, value: Any) -> None:
    if value_type == "int":
        if not isinstance(value, int) or isinstance(value, bool):
            raise app_error(400, ErrorCode.VALIDATION, reason="value must be int")
    elif value_type == "float":
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise app_error(400, ErrorCode.VALIDATION, reason="value must be float")
    elif value_type == "bool":
        if not isinstance(value, bool):
            raise app_error(400, ErrorCode.VALIDATION, reason="value must be bool")
    elif value_type == "string":
        if not isinstance(value, str):
            raise app_error(400, ErrorCode.VALIDATION, reason="value must be string")
    # "json" accepts anything


# ─────────────── Seed defaults ───────────────


_DEFAULTS: list[tuple[str, Any, str, str, str]] = [
    # (key, value, label_fa, description_fa, value_type)
    # Commission pricing (ADR 0015 + the 2026-07-31 unification). These five keys
    # are the whole rule; operations/gift/commission.py is the only reader, and
    # the admin Pricing card is the only writer. They are hidden from the generic
    # settings table on purpose — editing `commission.mode` next to
    # `commission.percent` in two separate modals is how a half-applied rule
    # happens.
    (
        "commission.mode",
        "simple",
        "شیوه‌ی محاسبه‌ی کارمزد",
        "simple = ثابت + درصد | formula = فرمول پیشرفته",
        "string",
    ),
    (
        "commission.fixed_rial",
        5000,
        "کارمزد ثابت (ریال)",
        "مبلغ ثابتی که به هر هدیه اضافه می‌شود",
        "int",
    ),
    (
        "commission.percent",
        0.0,
        "درصد کارمزد",
        "درصدی از مبلغ هدیه که به کارمزد ثابت اضافه می‌شود (۰ یعنی بدون درصد)",
        "float",
    ),
    (
        "commission.min_rial",
        0,
        "حداقل کارمزد (ریال)",
        "کارمزد هرگز از این مقدار کمتر نمی‌شود",
        "int",
    ),
    (
        "commission.max_rial",
        0,
        "حداکثر کارمزد (ریال)",
        "سقف کارمزد — مقدار ۰ یعنی بدون سقف",
        "int",
    ),
    (
        "payment.active_gateway",
        "mock",
        "درگاه پرداخت فعال",
        "mock | zarinpal | idpay | nextpay",
        "string",
    ),
    (
        "mock_gateway.enabled",
        True,
        "فعال‌سازی Mock Gateway",
        "در dev باید true باشد، در prod باید false",
        "bool",
    ),
    (
        # The key name the refund service actually reads. The panel used to seed
        # `refund.auto_threshold_rial`, which nothing read — so the threshold an
        # operator set was never the one applied.
        "refund.auto_approval_threshold_rial",
        1_000_000,
        "آستانه‌ی تأیید استرداد (ریال)",
        "استرداد تا این مبلغ خودکار تأیید می‌شود؛ بالاتر از آن نیاز به تأیید سوپرادمین دارد",
        "int",
    ),
    # Suspicious-profile detection — repeated separate payments by one profile
    # into one ceremony. A multi-honoree gift is ONE payment, so these counts
    # mean "how many times did this person go through the gateway".
    (
        "risk.duplicate_payment_detection_enabled",
        True,
        "شناسایی پروفایل مشکوک",
        "بررسی پرداخت‌های تکراری یک پروفایل در یک مراسم پس از هر پرداخت موفق",
        "bool",
    ),
    (
        "risk.duplicate_payment_report_threshold",
        2,
        "آستانه‌ی گزارش پروفایل مشکوک",
        "از این تعداد پرداخت جداگانه در یک مراسم به بالا، پروفایل در گزارش مشکوک ثبت می‌شود",
        "int",
    ),
    (
        "risk.duplicate_payment_suspend_threshold",
        5,
        "آستانه‌ی تعلیق خودکار پروفایل",
        "از این تعداد پرداخت جداگانه در یک مراسم به بالا، پروفایل برای بررسی بیشتر معلق می‌شود",
        "int",
    ),
    (
        "risk.duplicate_payment_auto_suspend_enabled",
        True,
        "تعلیق خودکار پروفایل مشکوک",
        "اگر خاموش باشد فقط گزارش ثبت می‌شود و هیچ حسابی خودکار معلق نمی‌شود",
        "bool",
    ),
    (
        "support.ceremony_report_max_per_phone_per_day",
        3,
        "سقف گزارش مراسم برای هر شماره در شبانه‌روز",
        "بیش از این تعداد گزارش مشکل مراسم از یک شماره در ۲۴ ساعت پذیرفته نمی‌شود",
        "int",
    ),
    ("sms.sender_id", "Aeino", "Sender ID پیامک", "نام/شماره فرستنده پیامک‌های آیینو", "string"),
    (
        "stepup.otp_ttl_seconds",
        300,
        "TTL کد OTP تشدید احراز هویت (ثانیه)",
        "مدت اعتبار کد یکبارمصرف پیش از عملیات حساس (احراز هویت ثبت‌احوال / افزودن کارت بانکی)",
        "int",
    ),
    (
        "brand.name_fa",
        "آیینو",
        "نام برند (فارسی)",
        "نام نمایش‌داده‌شده در پیامک‌ها و رسیدها",
        "string",
    ),
    (
        "brand.support_phone",
        "021-12345678",
        "تلفن پشتیبانی",
        "نمایش در پیامک‌ها و صفحه‌ی پشتیبانی",
        "string",
    ),
    # Gift module bounds (ADR 0018)
    (
        "gift.min_amount_rial",
        100_000,
        "حداقل مبلغ هدیه (ریال)",
        "زیر این مبلغ، فرم هدیه پذیرفته نمی‌شود",
        "int",
    ),
    (
        "gift.max_amount_rial",
        1_000_000_000,
        "حداکثر مبلغ هدیه (ریال)",
        "بالای این مبلغ، هشدار به مهمان نمایش داده می‌شود",
        "int",
    ),
    (
        "gift.ceremony_confirmation_message",
        "لطفاً پیش از پرداخت، از صحیح بودن مراسم انتخابی اطمینان حاصل کنید. "
        "این هدیه پس از پرداخت قابل بازگشت نیست.",
        "پیام تاییدیه مراسم پیش از پرداخت",
        "قبل از رفتن به صفحه پرداخت به مهمان نمایش داده می‌شود؛ "
        "مهمان باید تیک تایید را بزند تا ادامه دهد",
        "string",
    ),
    (
        "gift.confirmation_intro",
        "پرداخت همیاری شما برای مراسم با اطلاعات زیر می‌باشد",
        "عنوان کادر تاییدیه مراسم",
        "جمله‌ای که بالای کادر مشخصات مراسم (نوع، میزبان، زمان، مکان) به مهمان نشان داده می‌شود",
        "string",
    ),
    (
        "gift.acknowledgement_text",
        "اطلاعات مراسم را خواندم و با آگاهی کامل از مقررات {disclaimer} آیینو "
        "صحت آن را تایید می‌کنم",
        "متن تیک تاییدیه مهمان",
        "تا این تیک زده نشود دکمه‌ی همیاری غیرفعال است. "
        "عبارت {disclaimer} یک نگهدارنده است و به لینک «سلب مسئولیت» تبدیل می‌شود — "
        "آن را حذف نکنید؛ در صورت حذف، لینک به انتهای جمله منتقل می‌شود",
        "string",
    ),
    (
        "gift.disclaimer_text",
        "آیینو صرفاً بستری برای انتقال وجه همیاری میان مهمان و میزبان است و در "
        "برگزاری مراسم، صحت اطلاعات درج‌شده و تعهدات میزبان هیچ نقش و مسئولیتی ندارد. "
        "مسئولیت درستی عنوان مراسم، نام میزبان، زمان و مکان بر عهده‌ی ثبت‌کننده‌ی مراسم است. "
        "پیش از پرداخت، از انتخاب مراسم درست اطمینان حاصل کنید؛ وجه پرداخت‌شده پس از "
        "تایید درگاه، جز در موارد پیش‌بینی‌شده در قوانین بازگشت وجه، قابل استرداد نیست.",
        "متن سلب مسئولیت (مهمان)",
        "با کلیک روی لینک «سلب مسئولیت» در متن تیک تاییدیه به مهمان نمایش داده می‌شود",
        "string",
    ),
    (
        "aeino.base_url",
        "https://aeino.ir",
        "آدرس عمومی سایت",
        "برای ساخت لینک‌های اشتراک‌گذاری در پیامک‌ها",
        "string",
    ),
    # ─── Ceremony Registration v2 (ADR 0020) ───
    (
        "ceremony.setup_fee",
        2_000_000,
        "کارمزد ثبت مراسم (ریال)",
        "مبلغ ثابتی که میزبان یک‌بار در زمان ثبت مراسم پرداخت می‌کند — منبع درآمد اصلی فاز ۱",
        "int",
    ),
    (
        "ceremony.pending_payment_ttl_hours",
        48,
        "TTL مراسم بدون پرداخت (ساعت)",
        "پس از این بازه، مراسم‌های pending_payment توسط scheduler به expired منتقل می‌شوند",
        "int",
    ),
    (
        "ceremony.active_types",
        '["wedding","funeral"]',
        "انواع مراسم فعال",
        "JSON آرایه از code انواع مراسم قابل انتخاب در wizard — در فاز ۱ فقط wedding و funeral",
        "json",
    ),
    (
        "ceremony.funeral_past_date_window_days",
        10,
        "پنجره‌ی تاریخ گذشته‌ی مجلس ترحیم (روز)",
        "حداکثر فاصله‌ی روز فوت تا روز ثبت مراسم در گذشته",
        "int",
    ),
    # ─── Gift-acceptance window (ADR 0028) ───
    (
        "ceremony.gift_window_hours",
        48,
        "مهلت دریافت همیاری (ساعت)",
        "از لحظه‌ی اولین همیاری موفق، مراسم این تعداد ساعت همیاری می‌پذیرد و سپس "
        "خودکار «بسته» می‌شود. مقدار ۰ یعنی غیرفعال (بدون بسته‌شدن خودکار). "
        "تغییر این مقدار فقط روی مراسم‌هایی اثر دارد که هنوز اولین همیاری‌شان "
        "ثبت نشده — مهلت مراسم‌های در جریان جابه‌جا نمی‌شود",
        "int",
    ),
    (
        "ceremony.gift_window_grace_minutes",
        30,
        "ارفاق پرداخت در جریان (دقیقه)",
        "پرداختی که پیش از پایان مهلت به درگاه رفته، تا این تعداد دقیقه پس از "
        "مهلت هم تأیید می‌شود — تا پول مهمانی که سر وقت اقدام کرده در صف استرداد "
        "گیر نکند. دیرتر از آن رد می‌شود",
        "int",
    ),
    # ─── No-gift auto-close (ADR 0040, sibling of ADR 0028) ───
    (
        "ceremony.no_gift_auto_close_hours",
        168,
        "مهلت بسته‌شدن خودکار مراسم بدون هیچ همیاری (ساعت)",
        "اگر پس از انتشار مراسم، تا این تعداد ساعت هیچ همیاری موفقی برای آن ثبت "
        "نشود، مراسم به‌صورت خودکار «بسته» می‌شود. مقدار ۰ یعنی غیرفعال (بدون "
        "بسته‌شدن خودکار). پیش‌فرض: یک هفته (۱۶۸ ساعت). اولین همیاری موفق این "
        "شمارش را کاملاً کنار می‌گذارد و به‌جایش مهلت جداگانه‌ی "
        "«ceremony.gift_window_hours» را فعال می‌کند",
        "int",
    ),
    # ─── Invitations (host guest list) ───
    (
        "invitation.max_recipients_per_ceremony",
        500,
        "سقف مهمانان دعوت‌نامه در هر مراسم",
        "بیشترین تعداد مخاطبی که میزبان می‌تواند برای یک مراسم ثبت کند — "
        "ردیف‌های اضافه‌ی یک ورودی گروهی رد می‌شوند و به میزبان گزارش می‌شود",
        "int",
    ),
    (
        "invitation.import_max_rows",
        1000,
        "سقف ردیف در هر ورودی گروهی دعوت‌نامه",
        "بیشترین تعداد ردیفی که در یک درخواست (فایل اکسل یا انتخاب از دفترچه‌تلفن) "
        "پذیرفته می‌شود — محافظ اندازه‌ی درخواست، مستقل از سقف کل مهمانان",
        "int",
    ),
    # ─── Invitations — dispatch pricing (ADR 0035; flat per-recipient 1405/06/01) ───
    (
        "invitation.per_recipient_fee_rial",
        50_000,
        "هزینه‌ی ارسال دعوت‌نامه به‌ازای هر نفر (ریال)",
        "مبلغ ثابتی که به‌ازای هر مخاطبِ ثبت‌شده دریافت می‌شود؛ کل مبلغ سفارش برابرِ "
        "این عدد ضربدر تعداد نفراتِ ارسال‌نشده است",
        "int",
    ),
    (
        "invitation.max_attempts",
        3,
        "سقف تلاش ارسال به هر مخاطب",
        "اگر پیامک به مخاطبی نرسد، سامانه تا این تعداد دوباره تلاش می‌کند — یک محافظِ "
        "داخلیِ اطمینان از رسیدن پیام. هر نوبتِ ارسالِ موفق یک اعتبار مصرف می‌کند",
        "int",
    ),
    (
        "invitation.max_body_length",
        70,
        "سقف طول متن دعوت‌نامه (نویسه)",
        "متن دعوت‌نامه پس از جای‌گذاری نام مهمان و لینک مراسم نباید از این عدد بلندتر "
        "شود. ۷۰ نویسه دقیقاً یک پیامک فارسی است؛ بالاتر از آن، هزینه‌ی هر مهمان دو "
        "برابر می‌شود بدون آنکه هیچ عددی در سامانه تغییر کند",
        "int",
    ),
    (
        "invitation.order_payment_ttl_minutes",
        30,
        "مهلت پرداخت سفارش دعوت‌نامه (دقیقه)",
        "سفارشی که در این مدت پرداخت نشود منقضی می‌شود و مخاطبانش آزاد می‌شوند تا "
        "سفارش بعدی بتواند آن‌ها را بردارد",
        "int",
    ),
    (
        "invitation.dispatch_batch_size",
        50,
        "تعداد ارسال در هر نوبت اجرای صف دعوت‌نامه",
        "صف دعوت‌نامه هر نیم‌دقیقه اجرا می‌شود و در هر بار حداکثر این تعداد پیامک "
        "می‌فرستد — سقف فشار روی سرویس‌دهنده‌ی پیامک",
        "int",
    ),
    (
        "invitation.retry_backoff_seconds",
        900,
        "فاصله‌ی تلاش مجدد دعوت‌نامه (ثانیه)",
        "پس از یک ارسال ناموفق، این مدت صبر می‌شود و سپس نوبت بعدی همان مخاطب امتحان می‌شود",
        "int",
    ),
    (
        "host.min_age_years",
        18,
        "حداقل سن میزبان (سال)",
        "میزبان زیر این سن نمی‌تواند مراسم ثبت کند",
        "int",
    ),
    # The agreement text and its active version are NOT settings — they live in
    # `agreement_documents` and are managed from the admin Agreements page
    # (ADR 0026). See _RETIRED_BY_AGREEMENT_DOCUMENTS above.
    (
        "legal.max_upload_bytes",
        5_242_880,
        "حداکثر حجم فایل توافق‌نامه (بایت)",
        "سقف حجم فایل docx آپلودی توافق‌نامه — پیش‌فرض ۵ مگابایت",
        "int",
    ),
    (
        "external.host_identity_verification_enabled",
        False,
        "فعال‌سازی استعلام هویت میزبان (NIO)",
        "در MVP false — وقتی API ثبت احوال وصل شد، true می‌شود",
        "bool",
    ),
    (
        "external.death_inquiry_enabled",
        False,
        "فعال‌سازی استعلام فوت",
        "در MVP false — وقتی API ثبت احوال وصل شد، true می‌شود",
        "bool",
    ),
    (
        "external.sheba_owner_match_enabled",
        False,
        "فعال‌سازی تطبیق نام شبا (شاپرک)",
        "در MVP false — وقتی API شاپرک وصل شد، true می‌شود",
        "bool",
    ),
    # ─── Notification retry (§2.10) ───
    (
        "notification.max_retry_attempts",
        3,
        "حداکثر تلاش ارسال مجدد پیامک",
        "بعد از این تعداد خطا، وضعیت اعلان به dead_letter تغییر می‌کند",
        "int",
    ),
    (
        "notification.retry_backoff_base_seconds",
        300,
        "تأخیر پایه ارسال مجدد (ثانیه)",
        "فاصله‌ی اول = base×1 ثانیه، دوم = base×2 و الی آخر",
        "int",
    ),
    # ─── Scheduler: KYC poll (§2.13) ───
    (
        "kyc.poll_batch_size",
        50,
        "تعداد KYC قابل poll در هر اجرا",
        "حداکثر تعداد کاربران pending که هر بار به provider استعلام می‌شوند",
        "int",
    ),
    # ─── Scheduler: balance snapshot (§2.13) ───
    (
        "balance_snapshot.enabled",
        True,
        "فعال‌سازی snapshot روزانه‌ی موجودی",
        "اگر false باشد، scheduler این job را رد می‌کند",
        "bool",
    ),
    # ─── Global theme configuration (Phase ST) ───
    (
        "theme.color_primary",
        "#C49A3C",
        "رنگ اصلی برند",
        "رنگ دکمه‌ها، لینک‌ها و عناصر فعال",
        "string",
    ),
    (
        "theme.color_primary_fg",
        "#FFFFFF",
        "رنگ متن روی رنگ اصلی",
        "رنگ متن روی دکمه‌های رنگی",
        "string",
    ),
    ("theme.color_accent", "#8B5E3C", "رنگ تأکیدی", "رنگ ثانویه برای نشانگرها و تزئینات", "string"),
    ("theme.color_bg", "#FDFBF7", "رنگ پس‌زمینه صفحه", "رنگ پس‌زمینه‌ی عمومی سایت", "string"),
    ("theme.color_surface", "#FFFFFF", "رنگ سطح کارت", "پس‌زمینه‌ی کارت‌ها و پانل‌ها", "string"),
    ("theme.color_border", "#E5E0D8", "رنگ حاشیه", "رنگ خط‌های جداکننده و border", "string"),
    ("theme.color_text", "#2C2520", "رنگ متن اصلی", "رنگ متن پیش‌فرض در سراسر سایت", "string"),
    (
        "theme.font_body",
        "Vazir",
        "فونت اصلی",
        "فونت سراسری سایت — فقط از allowlist انتخاب شود",
        "string",
    ),
    ("theme.radius", "8px", "شعاع گوشه", "شعاع گوشه‌ی المان‌ها (مثلاً ۸px)", "string"),
    # ─── Accounting auto-posting (ACC-1 / G-32) ───
    (
        "accounting.auto_posting_enabled",
        True,
        "ثبت خودکار سند حسابداری",
        "اگر true باشد، هدیه/کارمزد ثبت مراسم/کارمزد دعوت‌نامه/تسویه/بازگشت وجه "
        "به‌صورت خودکار سند می‌سازند",
        "bool",
    ),
    (
        "accounting.system_actor_user_id",
        0,
        "شناسه‌ی کاربر سیستمی حسابداری",
        "ثبت‌کننده‌ی اسناد خودکار — ۰ یعنی سیستم (انسان نیست)",
        "int",
    ),
    (
        "accounting.account_gateway",
        "1102",
        "کد حساب درگاه پرداخت",
        "حساب تفصیلی که هدایای ورودی به آن بدهکار و بازگشت وجه از آن بستانکار می‌شود",
        "string",
    ),
    (
        "accounting.account_host_payable",
        "2101",
        "کد حساب تعهد تسویه به میزبان",
        "حساب تفصیلی بدهی به میزبان‌ها (تسویه از آن بدهکار، هدیه به آن بستانکار)",
        "string",
    ),
    (
        "accounting.account_commission_revenue",
        "4101",
        "کد حساب درآمد کارمزد هدیه",
        "حساب تفصیلی درآمد کارمزد افزوده روی هدیه",
        "string",
    ),
    (
        "accounting.account_setup_fee_revenue",
        "4102",
        "کد حساب درآمد کارمزد ثبت مراسم",
        "حساب تفصیلی درآمدی که کارمزد ثبت مراسم هنگام انتشار به آن بستانکار می‌شود",
        "string",
    ),
    (
        "accounting.account_invitation_revenue",
        "4103",
        "کد حساب درآمد کارمزد دعوت‌نامه",
        "حساب تفصیلی درآمدی که کارمزد سفارش دعوت‌نامه پس از پرداخت به آن بستانکار می‌شود",
        "string",
    ),
    (
        "accounting.account_company_bank",
        "1103",
        "کد حساب بانکی شرکت",
        "حساب تفصیلی بانک شرکت که تسویه به میزبان از آن بستانکار می‌شود",
        "string",
    ),
    (
        "accounting.account_retained_earnings",
        "3201",
        "کد حساب سود انباشته",
        "حساب تفصیلی سرمایه که سند اختتامیه سود/زیان دوره را به آن منتقل می‌کند (بستن سال)",
        "string",
    ),
    # ─── Landing page copy (public homepage, GET /api/content/landing) ───
    (
        "landing.tagline",
        "به رسم  ، قدیم به سبک جدید",
        "شعار صفحه اصلی",
        "زیر نام برند در هدر صفحه اصلی",
        "string",
    ),
    (
        "landing.description",
        "پلتفرم پرداخت الکترونیکی هدایا و همیاری  جشن عروسی و مراسم یادبود",
        "توضیح کوتاه صفحه اصلی",
        "جمله‌ی معرفی زیر شعار در هدر صفحه اصلی",
        "string",
    ),
    ("landing.cta_host", "ورود", "متن دکمه ورود میزبان", "دکمه‌ی اصلی هدر صفحه اصلی", "string"),
    (
        "landing.cta_guest",
        "پرداخت همیاری",
        "متن دکمه ورود مهمان",
        "دکمه‌ی ثانویه هدر صفحه اصلی",
        "string",
    ),
    (
        "landing.cta_guest_desc",
        "کد مراسم دارید؟",
        "زیرنویس دکمه مهمان",
        "متن کوچک زیر دکمه‌ی ورود مهمان",
        "string",
    ),
    (
        "landing.modes_title",
        "برای هر آیینی",
        "عنوان بخش «دو حالت»",
        "عنوان سکشن جشن/یادبود در صفحه اصلی",
        "string",
    ),
    (
        "landing.mode_festive_title",
        "جشن و شادی",
        "عنوان حالت جشن",
        "کارت جشن در بخش «دو حالت»",
        "string",
    ),
    (
        "landing.mode_festive_desc",
        "جشن عروسی، نامزدی، تولد — هدایا با محبت و به نام فرستنده ثبت می‌شوند",
        "توضیح حالت جشن",
        "متن کارت جشن در بخش «دو حالت»",
        "string",
    ),
    (
        "landing.mode_somber_title",
        "یادبود و همدردی",
        "عنوان حالت یادبود",
        "کارت یادبود در بخش «دو حالت»",
        "string",
    ),
    (
        "landing.mode_somber_desc",
        "مجلس ترحیم و مراسم عزاداری — یادبود با احترام و آرامش ثبت می‌شود",
        "توضیح حالت یادبود",
        "متن کارت یادبود در بخش «دو حالت»",
        "string",
    ),
    (
        "landing.how_title",
        "چطور کار می‌کند؟",
        "عنوان بخش «چطور کار می‌کند»",
        "عنوان سکشن سه‌مرحله‌ای صفحه اصلی",
        "string",
    ),
    ("landing.step1_title", "مراسم بسازید", "عنوان مرحله ۱", "سکشن «چطور کار می‌کند»", "string"),
    (
        "landing.step1_desc",
        "در ۲ دقیقه صفحه مراسم خود را بسازید",
        "توضیح مرحله ۱",
        "سکشن «چطور کار می‌کند»",
        "string",
    ),
    ("landing.step2_title", "لینک بفرستید", "عنوان مرحله ۲", "سکشن «چطور کار می‌کند»", "string"),
    (
        "landing.step2_desc",
        "لینک یا QR کد را با مهمانان به اشتراک بگذارید",
        "توضیح مرحله ۲",
        "سکشن «چطور کار می‌کند»",
        "string",
    ),
    (
        "landing.step3_title",
        "هدایا دریافت کنید",
        "عنوان مرحله ۳",
        "سکشن «چطور کار می‌کند»",
        "string",
    ),
    (
        "landing.step3_desc",
        "هدایا مستقیم به حساب شما واریز می‌شود",
        "توضیح مرحله ۳",
        "سکشن «چطور کار می‌کند»",
        "string",
    ),
    ("landing.trust_secure", "پرداخت امن", "عنوان نشان اعتماد", "سکشن پایانی صفحه اصلی", "string"),
    (
        "landing.trust_secure_note",
        "پرداخت از طریق درگاه معتبر بانکی",
        "توضیح نشان اعتماد",
        "متن کوچک زیر نشان اعتماد در صفحه اصلی",
        "string",
    ),
    # ─── Gift result page (post-payment message, GET /gifts/config) ───
    (
        "gift.result_festive_title",
        "هدیه شما با عشق ثبت شد",
        "عنوان نتیجه موفق (جشن)",
        "صفحه‌ی نتیجه پس از پرداخت موفق برای مراسم جشن",
        "string",
    ),
    (
        "gift.result_festive_body",
        "امیدواریم لحظات شادی را در کنار هم تجربه کنید. با آرزوی بهترین‌ها برای شما.",
        "متن نتیجه موفق (جشن)",
        "صفحه‌ی نتیجه پس از پرداخت موفق برای مراسم جشن",
        "string",
    ),
    (
        "gift.result_somber_title",
        "یادبود شما با احترام ثبت شد",
        "عنوان نتیجه موفق (یادبود)",
        "صفحه‌ی نتیجه پس از پرداخت موفق برای مراسم یادبود",
        "string",
    ),
    (
        "gift.result_somber_body",
        "تسلیت ما را پذیرا باشید. روحشان شاد و یادشان گرامی باد.",
        "متن نتیجه موفق (یادبود)",
        "صفحه‌ی نتیجه پس از پرداخت موفق برای مراسم یادبود",
        "string",
    ),
    (
        "gift.result_failure_title",
        "پرداخت ناموفق بود",
        "عنوان نتیجه ناموفق",
        "صفحه‌ی نتیجه وقتی پرداخت شکست می‌خورد",
        "string",
    ),
    (
        "gift.result_failure_hint",
        "مشکلی در پرداخت رخ داد — لطفاً دوباره تلاش کنید",
        "متن نتیجه ناموفق",
        "صفحه‌ی نتیجه وقتی پرداخت شکست می‌خورد",
        "string",
    ),
]


async def svc_seed_defaults(db: AsyncSession) -> int:
    """Idempotent — ensure all default keys exist, then re-apply panel visibility.

    Returns the number of newly inserted keys (the visibility back-fill is
    reported separately by :func:`svc_apply_hidden_keys`, which this calls so a
    deploy onto an existing DB withdraws the superseded copy keys without
    needing a bespoke data migration).
    """
    inserted = 0
    for key, value, label, desc, vtype in _DEFAULTS:
        existing = await crud_get_setting(db, key)
        if existing is None:
            await crud_upsert_setting(db, key, value, label, desc, vtype, True)
            inserted += 1
    await svc_apply_hidden_keys(db)
    return inserted


async def svc_apply_hidden_keys(db: AsyncSession) -> int:
    """Hide every key that has a dedicated editor elsewhere. Idempotent.

    Four registries: copy owned by the Content Studio, the gift pricing rule
    owned by the Pricing card, the invitation send pricing owned by the
    Invitation Pricing card, and the brand palette owned by the Theme Config page.
    Returns how many rows changed this run — 0 on a DB that is already in sync,
    so a redeploy is silent. Only ever sets the flag: un-hiding is a deliberate
    act (remove the key from the registry), never a side effect of a deploy.
    """
    return await crud_set_hidden(
        db,
        sorted(
            _SUPERSEDED_BY_CONTENT_STUDIO
            | _OWNED_BY_PRICING_CARD
            | _OWNED_BY_INVITATION_PRICING_CARD
            | _OWNED_BY_THEME_CONFIG
        ),
        True,
    )


async def svc_retired_pricing_values(db: AsyncSession) -> dict[str, Any]:
    """``{key: value}`` for the retired pricing keys still present in the DB.

    Read facade for the migrate-time carry-across, so the gift/refund modules
    never query ``system_settings`` themselves.
    """
    values: dict[str, Any] = {}
    for key in sorted(_RETIRED_BY_PRICING):
        row = await crud_get_setting(db, key)
        if row is not None:
            values[key] = row["value"]
    return values


async def svc_purge_retired_pricing_keys(db: AsyncSession) -> int:
    """Delete the pricing keys superseded by the unified rule. Idempotent.

    Callers must carry an operator-edited value across BEFORE calling this — see
    the module comment on ``_RETIRED_BY_PRICING``.
    """
    return await crud_delete_settings(db, sorted(_RETIRED_BY_PRICING))


async def svc_retired_legal_texts(db: AsyncSession) -> dict[str, str]:
    """The legal bodies still sitting in ``legal.text_*`` rows, as ``{key: value}``.

    Read-only facade for the migrate-time hand-off: the legal module needs the
    stored text to decide whether an operator had edited it, and must not query
    ``system_settings`` itself (module-boundary rule). Non-string values are
    skipped — a legal body is always a string.
    """
    rows = await crud_list_settings_by_prefix(db, _RETIRED_LEGAL_TEXT_PREFIX)
    return {str(r["key"]): r["value"] for r in rows if isinstance(r["value"], str)}


async def svc_purge_retired_legal_keys(db: AsyncSession) -> int:
    """Delete the settings rows superseded by ``agreement_documents``. Idempotent.

    Returns the number of rows removed — 0 on a DB that never had them (a fresh
    install) and on every redeploy after the first. Callers must carry any
    operator-edited body across BEFORE calling this; see the module comment on
    ``_RETIRED_BY_AGREEMENT_DOCUMENTS`` for why these are deleted rather than
    hidden.
    """
    removed = await crud_delete_settings(db, sorted(_RETIRED_BY_AGREEMENT_DOCUMENTS))
    removed += await crud_delete_settings_by_prefix(db, _RETIRED_LEGAL_TEXT_PREFIX)
    return removed


async def svc_customised_copy_values(db: AsyncSession) -> dict[str, str]:
    """Copy the operator had actually written before the move to Content Studio.

    Returns ``{key: value}`` for every key in ``_SUPERSEDED_BY_CONTENT_STUDIO``
    whose stored value still differs from the one this registry ships. It is the
    facade the site_content back-fill reads, so that module never touches
    ``system_settings`` rows directly.

    Keys left at their shipped default are omitted deliberately: they carry no
    operator intent, and returning them would let the back-fill overwrite the
    (newer, production-sourced) site_content seed copy on a fresh install, where
    every settings row equals its default by construction.
    """
    shipped = {key: value for key, value, *_ in _DEFAULTS}
    customised: dict[str, str] = {}
    for key in sorted(_SUPERSEDED_BY_CONTENT_STUDIO):
        row = await crud_get_setting(db, key)
        if row is None:
            continue
        value = row["value"]
        # Copy keys are all value_type "string"; anything else on this key is
        # corrupt data, and guessing at it is worse than leaving it behind.
        if not isinstance(value, str) or value == shipped.get(key):
            continue
        customised[key] = value
    return customised
