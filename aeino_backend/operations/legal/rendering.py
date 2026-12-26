"""Substitute contract parameters, and check them before the host signs.

Two jobs, deliberately in one module because they must agree on what a
parameter *is*: the renderer that turns ``{event_date}`` into «۱۴۰۵/۰۵/۱۶», and
the validator that tells a host their ceremony has no venue recorded while they
can still go back a step and add one.

Rendering is scoped by :mod:`.placeholders` — only catalogued tokens are
substituted, so a brace an admin typed inside legal prose is left exactly as
written. Validation is scoped by the *contract*: a field is only demanded when
the active text actually references it, so a host is never blocked on a value
their own agreement never mentions.
"""

import html
import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import jdatetime

from operations.auth.utils import is_valid_iranian_national_id

from .placeholders import PLACEHOLDERS_BY_NAME
from .service import sanitize_agreement_html

# Iran has observed no DST since 2022, but the zone — not a hardcoded +03:30 —
# is what keeps a signature timestamp correct if that ever changes again.
TEHRAN = ZoneInfo("Asia/Tehran")

# Only `{name}` with a bare identifier is a candidate. Anything else in the text
# (a brace in prose, `{{`, `{ ماده ۳ }`) can never match, so it survives.
_TOKEN_RE = re.compile(r"\{([a-z][a-z0-9_]*)\}")

# Nobody double-braces a clause reference — `{{anything}}` is always an
# attempted parameter, in whatever language it was typed in. See
# `find_placeholder_mistakes`.
_DOUBLE_BRACE_RE = re.compile(r"\{\{[^{}]{1,80}\}\}")

_LATIN_TO_PERSIAN_DIGITS = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")

# Problem codes returned to the wizard; the front-end owns the Persian wording,
# same as every other backend-reported error (no Persian strings in services).
PROBLEM_MISSING = "missing"
PROBLEM_INVALID_NATIONAL_ID = "invalid_national_id"
PROBLEM_INVALID_PHONE = "invalid_phone"

_PHONE_RE = re.compile(r"^(?:\+98|0)9\d{9}$")


def fa_digits(value: str) -> str:
    """Latin digits and grouping commas → their Persian counterparts."""
    return value.translate(_LATIN_TO_PERSIAN_DIGITS)


def fa_amount(toman: int) -> str:
    """Group by thousands, then render in Persian digits."""
    return fa_digits(f"{toman:,}")


def to_jalali(value: date | None) -> str:
    """Gregorian date → «YYYY/MM/DD» Jalali in Persian digits, '' when unset.

    Storage stays Gregorian (project convention); every *display* of a date is
    Jalali, and a contract is the last place to make a reader convert in their
    head.
    """
    if value is None:
        return ""
    return fa_digits(jdatetime.date.fromgregorian(date=value).strftime("%Y/%m/%d"))


def used_placeholders(content_html: str) -> set[str]:
    """Catalogued tokens the given contract body actually references."""
    return {name for name in _TOKEN_RE.findall(content_html) if name in PLACEHOLDERS_BY_NAME}


def find_placeholder_mistakes(content_html: str) -> list[str]:
    """Placeholder-shaped text that will never substitute, verbatim as typed.

    Two shapes are flagged, both from a real incident: an admin who typed
    ``{{تاریخ روز}}`` (double braces, Persian words, meant as "today's date")
    got exactly that literal text served to every host forever, because
    :data:`_TOKEN_RE` only recognises a single-braced, lowercase-ascii
    identifier — by design, so a stray brace in legal prose (``{ماده ۳}``) is
    never mistaken for a parameter and substituted into debris. This catches
    the two ways an author can *look* parametric and silently fail to be:

    * ``{{anything}}`` — nobody double-braces a clause reference; a double
      brace is always an attempted parameter, in whatever language it was
      typed in.
    * ``{lowercase_ascii}`` that is not in the catalogue — the right shape,
      wrong (likely mistyped) name, e.g. ``{host_name}`` for the real
      ``{host_full_name}``.

    Deliberately does **not** flag a bare non-ascii single brace (``{ماده
    ۳}``): that is exactly the legal-prose case the substitution regex itself
    is designed to leave alone, and flagging it here would drown the real
    signal in noise from every ordinary clause citation.

    Returns the distinct fragments in first-seen order — the same mistake
    repeated ten times in a long contract should read as one thing to fix,
    not ten identical warning lines.
    """
    mistakes = [m.group(0) for m in _DOUBLE_BRACE_RE.finditer(content_html)]
    mistakes += [
        m.group(0)
        for m in _TOKEN_RE.finditer(content_html)
        if m.group(1) not in PLACEHOLDERS_BY_NAME
    ]
    seen: dict[str, None] = {}
    for fragment in mistakes:
        seen.setdefault(fragment, None)
    return list(seen)


def build_contract_context(
    *,
    ceremony: dict[str, Any],
    host: dict[str, Any],
    ceremony_type_name: str,
    agreement_version: str,
    signed_at: datetime,
) -> dict[str, str]:
    """Resolve every catalogued parameter to the string it renders as.

    ``signed_at`` is passed in rather than read from the clock so the preview
    the host reads and the copy that gets hashed are built by the same code —
    the preview simply passes "now", and acceptance passes the timestamp it is
    about to persist.
    """
    local_signed = signed_at.astimezone(TEHRAN)

    province = (ceremony.get("event_province") or "").strip()
    city = (ceremony.get("event_city") or "").strip()
    venue = (ceremony.get("event_venue_name") or "").strip()
    primary = (ceremony.get("beneficiary_primary_name") or "").strip()
    secondary = (ceremony.get("beneficiary_secondary_name") or "").strip()

    setup_fee_rial = int(ceremony.get("setup_fee_amount") or 0)

    return {
        # Ceremony. The title is composed, not stored — `display_name` is
        # `ceremony_display_name_expr()`, the same «نوع + نام ذی‌نفعان» string
        # the rest of the product calls the ceremony by.
        "ceremony_title": (ceremony.get("display_name") or "").strip(),
        "ceremony_type": ceremony_type_name,
        "event_date": to_jalali(ceremony.get("event_date")),
        "event_time": fa_digits((ceremony.get("event_time") or "").strip()),
        "event_province": province,
        "event_city": city,
        "event_venue_name": venue,
        "event_location": "، ".join(p for p in (province, city, venue) if p),
        "short_code": (ceremony.get("short_code") or "").strip(),
        # Host
        "host_full_name": (host.get("full_name") or "").strip(),
        "host_national_id": fa_digits((host.get("national_id") or "").strip()),
        "host_phone": fa_digits((host.get("phone") or "").strip()),
        "host_birth_date": to_jalali(host.get("birth_date")),
        # Beneficiaries
        "beneficiary_primary_name": primary,
        "beneficiary_primary_national_id": fa_digits(
            (ceremony.get("beneficiary_primary_national_id") or "").strip()
        ),
        "beneficiary_secondary_name": secondary,
        "beneficiary_secondary_national_id": fa_digits(
            (ceremony.get("beneficiary_secondary_national_id") or "").strip()
        ),
        "beneficiary_names": f"{primary} و {secondary}" if secondary else primary,
        # Contract
        "setup_fee_toman": fa_amount(setup_fee_rial // 10),
        "agreement_version": fa_digits(agreement_version),
        "signed_at_date": to_jalali(local_signed.date()),
        "signed_at_time": fa_digits(local_signed.strftime("%H:%M")),
        "signed_at_datetime": (
            f"{to_jalali(local_signed.date())} ساعت {fa_digits(local_signed.strftime('%H:%M'))}"
        ),
    }


def validate_contract_context(
    content_html: str,
    ctx: dict[str, str],
    *,
    raw_host_national_id: str | None = None,
    raw_beneficiary_primary_national_id: str | None = None,
    raw_beneficiary_secondary_national_id: str | None = None,
    raw_host_phone: str | None = None,
) -> list[dict[str, str]]:
    """Problems a host can still fix, for the parameters this contract uses.

    Returns one entry per problem: ``{placeholder, label, code}``. An empty list
    means every parameter the contract names is present and well-formed.

    Checksums are run on the *raw* values, not the Persian-digit display forms
    in ``ctx`` — a national ID is verified as the ten Latin digits it is stored
    as. They are only checked when the contract references the matching token,
    so this never turns into a second identity gate behind the wizard's own.
    """
    used = used_placeholders(content_html)
    problems: list[dict[str, str]] = []

    def report(name: str, code: str) -> None:
        placeholder = PLACEHOLDERS_BY_NAME[name]
        problems.append({"placeholder": name, "label": placeholder.label, "code": code})

    for name in sorted(used):
        placeholder = PLACEHOLDERS_BY_NAME[name]
        if placeholder.required and not ctx.get(name, "").strip():
            report(name, PROBLEM_MISSING)

    national_ids = (
        ("host_national_id", raw_host_national_id),
        ("beneficiary_primary_national_id", raw_beneficiary_primary_national_id),
        ("beneficiary_secondary_national_id", raw_beneficiary_secondary_national_id),
    )
    for nid_name, raw_nid in national_ids:
        if nid_name not in used:
            continue
        value = (raw_nid or "").strip()
        # An empty optional ID is not "invalid" — a funeral legitimately has no
        # second beneficiary. Absence is already reported above when required.
        if value and not is_valid_iranian_national_id(value):
            report(nid_name, PROBLEM_INVALID_NATIONAL_ID)

    if "host_phone" in used:
        phone = (raw_host_phone or "").strip()
        if phone and not _PHONE_RE.match(phone):
            report("host_phone", PROBLEM_INVALID_PHONE)

    return problems


def render_contract_html(content_html: str, ctx: dict[str, str]) -> str:
    """Substitute catalogued tokens into the (already-sanitized) contract body.

    Substituted values are **untrusted**: `event_venue_name`, the beneficiary
    names and `host_full_name` are free text the host typed, and the result is
    stored and later rendered as HTML. Two defences, and both are needed —
    neither closes the hole alone:

    1. ``html.escape(..., quote=True)``. Quotes matter, not just angle
       brackets: the sanitizer keeps a ``{token}`` written inside an attribute
       (``<a href="{event_venue_name}">`` survives authoring), so a value
       carrying ``"`` would otherwise close the attribute and open an event
       handler.
    2. Re-sanitizing the substituted output. Escaping cannot help when a token
       *is* an entire attribute value — ``javascript:alert(1)`` contains
       nothing to escape and would become a live ``href``. nh3 strips it.

    Sanitizing twice is safe: nh3 is idempotent over this allow-list (verified
    across headings, tables with colspan/align, lists, blockquotes and links),
    so the admin's approved markup passes through unchanged. Hashing happens on
    this return value, so the hash still covers exactly what is served.

    A token with no value substitutes to an empty string rather than being left
    visible: by the time this runs, validation has already refused to let a
    required parameter through, so what remains is a genuinely optional field
    (a funeral's second beneficiary) that should read as blank, not as debris.

    Substitution is a single pass — ``re.sub`` does not rescan what a callback
    returns — so a host who types ``{host_national_id}`` into their venue name
    gets that literal text back, not somebody's national ID.
    """

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in PLACEHOLDERS_BY_NAME:
            return match.group(0)
        return html.escape(ctx.get(name, ""), quote=True)

    return sanitize_agreement_html(_TOKEN_RE.sub(replace, content_html))
