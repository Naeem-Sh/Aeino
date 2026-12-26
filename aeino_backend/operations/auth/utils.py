"""Validation helpers used across auth-adjacent flows."""

from __future__ import annotations

import re
from datetime import date

_PERSIAN_ZERO = 0x06F0
_ARABIC_ZERO = 0x0660


def to_ascii_digits(raw: str) -> str:
    """Fold Persian (۰-۹) and Arabic-Indic (٠-٩) digits to ASCII 0-9.

    Used at every point a user-typed code (OTP, TOTP, national ID, card PAN,
    SHEBA) reaches validation or comparison — a Persian-keyboard client can
    submit ۰-۹ digits that ``str.isdigit()`` accepts but that never equal the
    ASCII string a hash/checksum was computed against, so the "correct" code
    is silently rejected forever until this runs.
    """
    out: list[str] = []
    for ch in raw:
        code = ord(ch)
        if _PERSIAN_ZERO <= code <= _PERSIAN_ZERO + 9:
            out.append(str(code - _PERSIAN_ZERO))
        elif _ARABIC_ZERO <= code <= _ARABIC_ZERO + 9:
            out.append(str(code - _ARABIC_ZERO))
        else:
            out.append(ch)
    return "".join(out)


def normalize_phone(raw: str) -> str:
    """Canonicalize an Iranian mobile number to E.164 (``+989XXXXXXXXX``).

    A phone number is the durable account key (``users.phone`` is unique, and
    ``get_user_by_phone`` / ``create_user`` are keyed on it verbatim). Clients
    may submit the same subscriber in several shapes — ``0912…``, ``0098912…``,
    ``98912…``, ``+98912…``, or with Persian/Arabic digits — so this MUST run at
    every auth entry point (request-otp, verify-otp, mobile verify-otp) before
    the string is used to look up or create an account. Without it, a re-login
    in a different format forks a brand-new empty account.

    Mirrors the frontend ``normalizePhone`` (aeino_frontend/src/shared/utils/
    phone.ts) rule-for-rule, and is idempotent for an already-canonical input.
    Best-effort: an input matching no rule is returned as its ASCII-digit string
    unchanged (never raises — validation is a separate concern).
    """
    digits = re.sub(r"\D", "", to_ascii_digits(raw))
    if digits.startswith("0098"):
        return "+98" + digits[4:]
    if digits.startswith("98") and len(digits) == 12:
        return "+" + digits
    if digits.startswith("09") and len(digits) == 11:
        return "+98" + digits[1:]
    if digits.startswith("9") and len(digits) == 10:
        return "+98" + digits
    return digits


def mock_otp_code(phone: str, length: int) -> str:
    """Predictable OTP for ``sms_provider == "mock"``: the last ``length`` digits of the phone.

    Shared by the login OTP and the step-up OTP so both issue the same code
    shape in mock mode. Never used with a real SMS provider.
    """
    digits = re.sub(r"\D", "", to_ascii_digits(phone))
    return digits[-length:].zfill(length)


def is_valid_iranian_national_id(nid: str) -> bool:
    """Validate the Iranian national ID checksum.

    Algorithm (per Ministry of Interior):
      1. Take the first 9 digits.
      2. Compute weighted_sum = sum(d_i * (10 - i)) for i in 0..8.
      3. remainder = weighted_sum % 11.
      4. Expected control digit = remainder if remainder < 2 else 11 - remainder.
      5. Compare with the 10th digit.

    All-same-digit strings (e.g. "1111111111") pass the math but are not
    issued by the registry — reject them.
    """
    if not isinstance(nid, str):
        return False
    nid = to_ascii_digits(nid)
    if not (len(nid) == 10 and nid.isascii() and nid.isdigit()):
        return False
    if len(set(nid)) == 1:
        return False
    control_digit = int(nid[9])
    weighted_sum = sum(int(nid[i]) * (10 - i) for i in range(9))
    remainder = weighted_sum % 11
    expected = remainder if remainder < 2 else (11 - remainder)
    return control_digit == expected


def age_in_years(birth: date, today: date | None = None) -> int:
    """Whole years elapsed from `birth` to `today` (default: today UTC)."""
    if today is None:
        today = date.today()
    years = today.year - birth.year
    if (today.month, today.day) < (birth.month, birth.day):
        years -= 1
    return years


# ─────────── Bank-account format helpers ───────────


def is_valid_card_pan(pan: str) -> bool:
    """16-digit numeric card PAN with Luhn checksum."""
    if not isinstance(pan, str):
        return False
    pan = to_ascii_digits(pan)
    if not (len(pan) == 16 and pan.isascii() and pan.isdigit()):
        return False
    digits = [int(c) for c in pan]
    # Luhn — double every second digit from the right.
    s = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        s += d
    return s % 10 == 0


def is_valid_iban_ir(iban: str) -> bool:
    """Iran SHEBA: 'IR' + 24 digits, total length 26. Validates the ISO 7064
    mod-97 checksum: move the first 4 chars to the end, replace letters with
    A=10..Z=35, mod 97 must equal 1.
    """
    if not (isinstance(iban, str) and len(iban) == 26 and iban.startswith("IR")):
        return False
    body = to_ascii_digits(iban[4:])
    if not (body.isascii() and body.isdigit()):
        return False
    # Rotate: country+check digits to the tail.
    rotated = body + "1827" + iban[2:4]  # I=18, R=27
    return int(rotated) % 97 == 1
