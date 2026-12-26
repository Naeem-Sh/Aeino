"""Catalogue of the ``{token}`` parameters an admin may write into a contract.

The hosting agreement is a contract, not a notice: it names the parties, the
ceremony, the amount and the moment of signature, the same way a paper contract
would. Until this catalogue existed the agreement pipeline had no substitution
step at all — whatever the admin typed reached every host verbatim, so a line
meant to read «تاریخ مراسم: ۱۴۰۵/۰۵/۱۶» showed whichever schematic date the
author had used as an example.

This module is the single source of truth behind four consumers:

* the substitution itself (``rendering.render_contract_html``),
* the pre-signature validation that tells a host which of their own values are
  missing or malformed while they can still go back and fix them,
* the parameter review block the wizard shows above the acceptance checkbox,
* the reference table in the admin agreement composer.

A token absent from this catalogue is left untouched in the text. That is the
deliberate choice over ``str.format``: legal prose contains stray braces, and a
contract that raises — or worse, silently swallows a clause — because someone
wrote «{ماده ۳}» is a far worse failure than an unsubstituted token.
"""

from dataclasses import dataclass

# ── Groups, in the order the admin reference table should list them ──────────

GROUP_CEREMONY = "ceremony"
GROUP_HOST = "host"
GROUP_BENEFICIARY = "beneficiary"
GROUP_CONTRACT = "contract"

GROUP_LABELS_FA: dict[str, str] = {
    GROUP_CEREMONY: "مشخصات مراسم",
    GROUP_HOST: "مشخصات میزبان",
    GROUP_BENEFICIARY: "مشخصات ذی‌نفع",
    GROUP_CONTRACT: "مبالغ و امضا",
}


@dataclass(frozen=True)
class ContractPlaceholder:
    """One ``{token}`` the contract body may contain.

    ``label`` names the field to the *host* — it heads the value in the
    pre-signature review block, so it reads as a form label rather than as a
    column name. ``source`` answers "an alias of what?" for the *admin*.

    ``required`` marks a parameter the host must have supplied before the
    contract can be signed. It gates validation only for tokens the active
    contract actually uses: a host is never asked to fill a field their
    contract never mentions.

    ``beneficiary_secondary_*`` is the reason ``required`` is not simply "all
    of them" — a funeral has one beneficiary, so the secondary tokens resolve
    to empty on a perfectly valid ceremony.
    """

    name: str
    group: str
    label: str
    source: str
    sample: str
    required: bool = True


PLACEHOLDERS: tuple[ContractPlaceholder, ...] = (
    # ── Ceremony ────────────────────────────────────────────────────────────
    ContractPlaceholder(
        name="ceremony_title",
        group=GROUP_CEREMONY,
        label="عنوان مراسم",
        source="«Ceremony.title»",
        sample="عروسی علی و سارا",
    ),
    ContractPlaceholder(
        name="ceremony_type",
        group=GROUP_CEREMONY,
        label="نوع مراسم",
        source="نام فارسی نوع مراسم — «CeremonyType.name_fa»",
        sample="عروسی",
    ),
    ContractPlaceholder(
        name="event_date",
        group=GROUP_CEREMONY,
        label="تاریخ مراسم",
        source="«Ceremony.event_date» به تقویم شمسی با ارقام فارسی",
        sample="۱۴۰۵/۰۵/۱۶",
    ),
    ContractPlaceholder(
        name="event_time",
        group=GROUP_CEREMONY,
        label="ساعت مراسم",
        source="«Ceremony.event_time» — متن آزاد واردشده توسط میزبان",
        sample="۱۹:۰۰",
        # Free text the wizard does not force; a contract that names it should
        # not block a host who left it blank.
        required=False,
    ),
    ContractPlaceholder(
        name="event_province",
        group=GROUP_CEREMONY,
        label="استان",
        source="«Ceremony.event_province»",
        sample="تهران",
    ),
    ContractPlaceholder(
        name="event_city",
        group=GROUP_CEREMONY,
        label="شهر",
        source="«Ceremony.event_city»",
        sample="تهران",
    ),
    ContractPlaceholder(
        name="event_venue_name",
        group=GROUP_CEREMONY,
        label="نام تالار / محل برگزاری",
        source="«Ceremony.event_venue_name»",
        sample="تالار پذیرایی بهار",
    ),
    ContractPlaceholder(
        name="event_location",
        group=GROUP_CEREMONY,
        label="نشانی مراسم",
        source="ترکیب استان، شهر و نام محل — برای یک بند نشانی یک‌خطی",
        sample="تهران، تهران، تالار پذیرایی بهار",
    ),
    ContractPlaceholder(
        name="short_code",
        group=GROUP_CEREMONY,
        label="کد مراسم",
        source=(
            "«Ceremony.short_code» — تا پیش از انتشار خالی است. جدا از این "
            "توکن، پس از انتشار مراسم، کد مراسم به‌همراه QR اختصاصی آن به‌صورت "
            "خودکار در پایان نسخه‌ی قابل‌دانلود از صفحه‌ی جزییات مراسم به‌عنوان "
            "پیوست افزوده می‌شود (ADR 0041) — این پیوست بخشی از متن امضاشده "
            "نیست و نیازی به درج دستی توکن ندارد؛ QR اختصاصی خودش توکن جداگانه‌ای "
            "ندارد چون تصویر است، نه متن."
        ),
        sample="AB12CD",
        # Generated at publish, i.e. *after* the setup fee is paid — it cannot
        # exist at signature time (ADR 0020).
        required=False,
    ),
    # ── Host ────────────────────────────────────────────────────────────────
    ContractPlaceholder(
        name="host_full_name",
        group=GROUP_HOST,
        label="نام و نام خانوادگی میزبان",
        source="«User.full_name» میزبان",
        sample="علی محمدی",
    ),
    ContractPlaceholder(
        name="host_national_id",
        group=GROUP_HOST,
        label="کد ملی میزبان",
        source="«User.national_id» با ارقام فارسی",
        sample="۰۰۱۲۳۴۵۶۷۸",
        # ADR 0024 moved host identity verification out of ceremony creation and
        # into withdrawal-time KYC — a host can reach step 3 with no national ID
        # on file at all. A contract naming this token must not deadlock every
        # host who hasn't been through KYC yet; it renders blank instead.
        required=False,
    ),
    ContractPlaceholder(
        name="host_phone",
        group=GROUP_HOST,
        label="شماره موبایل میزبان",
        source="«User.phone» با ارقام فارسی",
        sample="۰۹۱۲۱۲۳۴۵۶۷",
    ),
    ContractPlaceholder(
        name="host_birth_date",
        group=GROUP_HOST,
        label="تاریخ تولد میزبان",
        source="«User.birth_date» به تقویم شمسی با ارقام فارسی",
        sample="۱۳۷۰/۰۳/۱۵",
        # Same ADR 0024 reasoning as host_national_id — not collected at
        # ceremony creation, so a contract naming it cannot require it yet.
        required=False,
    ),
    # No host_iban placeholder: Sheba/IBAN declaration is scoped entirely to
    # withdrawal-time settlement setup and has no meaning at ceremony
    # creation — a host has not been asked for one yet, and the contract
    # signed at step 3 has nothing to say about it.
    # ── Beneficiary ─────────────────────────────────────────────────────────
    ContractPlaceholder(
        name="beneficiary_primary_name",
        group=GROUP_BENEFICIARY,
        label="نام ذی‌نفع اول",
        source="«Ceremony.beneficiary_primary_name» — داماد در عروسی، متوفی در ترحیم",
        sample="علی رضایی",
    ),
    ContractPlaceholder(
        name="beneficiary_primary_national_id",
        group=GROUP_BENEFICIARY,
        label="کد ملی ذی‌نفع اول",
        source="«Ceremony.beneficiary_primary_national_id» با ارقام فارسی",
        sample="۰۰۱۲۳۴۵۶۷۸",
    ),
    ContractPlaceholder(
        name="beneficiary_secondary_name",
        group=GROUP_BENEFICIARY,
        label="نام ذی‌نفع دوم",
        source="«Ceremony.beneficiary_secondary_name» — فقط در عروسی",
        sample="سارا کریمی",
        required=False,
    ),
    ContractPlaceholder(
        name="beneficiary_secondary_national_id",
        group=GROUP_BENEFICIARY,
        label="کد ملی ذی‌نفع دوم",
        source="«Ceremony.beneficiary_secondary_national_id» — فقط در عروسی",
        sample="۰۰۹۸۷۶۵۴۳۲",
        required=False,
    ),
    ContractPlaceholder(
        name="beneficiary_names",
        group=GROUP_BENEFICIARY,
        label="نام ذی‌نفعان",
        source="نام هر دو ذی‌نفع با «و» — در ترحیم فقط نام متوفی",
        sample="علی رضایی و سارا کریمی",
    ),
    # ── Contract / money / signature ────────────────────────────────────────
    ContractPlaceholder(
        name="setup_fee_toman",
        group=GROUP_CONTRACT,
        label="کارمزد ثبت (تومان)",
        source="«Ceremony.setup_fee_amount» تقسیم بر ۱۰، با ارقام فارسی و جداکنندهٔ هزارگان",
        sample="۵۰۰٬۰۰۰",
    ),
    ContractPlaceholder(
        name="agreement_version",
        group=GROUP_CONTRACT,
        label="نسخهٔ قرارداد",
        source="شمارهٔ نسخهٔ سند فعال — «AgreementDocument.version_number»",
        sample="v۲",
    ),
    ContractPlaceholder(
        name="signed_at_date",
        group=GROUP_CONTRACT,
        label="تاریخ امضا",
        source="لحظهٔ پذیرش قرارداد، به وقت تهران و تقویم شمسی",
        sample="۱۴۰۵/۰۵/۱۶",
    ),
    ContractPlaceholder(
        name="signed_at_time",
        group=GROUP_CONTRACT,
        label="ساعت امضا",
        source="لحظهٔ پذیرش قرارداد، به وقت تهران",
        sample="۱۴:۳۲",
    ),
    ContractPlaceholder(
        name="signed_at_datetime",
        group=GROUP_CONTRACT,
        label="تاریخ و ساعت امضا",
        source="تاریخ و ساعت پذیرش قرارداد در یک عبارت",
        sample="۱۴۰۵/۰۵/۱۶ ساعت ۱۴:۳۲",
    ),
)

PLACEHOLDERS_BY_NAME: dict[str, ContractPlaceholder] = {p.name: p for p in PLACEHOLDERS}

PREVIEW_SAMPLES: dict[str, str] = {p.name: p.sample for p in PLACEHOLDERS}
