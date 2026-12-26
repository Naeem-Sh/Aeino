"""Body sanitization — redact secrets before they hit audit_log."""

from typing import Any

# Case-insensitive substring matches against keys.
SENSITIVE_KEY_PATTERNS = (
    "password",
    "passwd",
    "code",
    "otp",
    "totp",
    "secret",
    "token",
    "csrf",
    "auth",
    "credential",
    "key",
    "private",
    "ssn",
    "iban",
    "sheba",
    "shaba",
    "national",  # national_id / national_code (کد ملی)
    "melli",  # kode_melli / code_melli transliterations
    "card",
    "cvv",
    "pin",
)

REDACTED = "[REDACTED]"


def _is_sensitive(key: str) -> bool:
    kl = key.lower()
    return any(p in kl for p in SENSITIVE_KEY_PATTERNS)


def sanitize_value(value: Any, depth: int = 0) -> Any:
    """Walk a JSON-able structure and redact sensitive keys. Caps depth + size."""
    if depth > 8:
        return "[DEPTH_LIMIT]"

    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in list(value.items())[:200]:
            if _is_sensitive(str(k)):
                out[str(k)] = REDACTED
            else:
                out[str(k)] = sanitize_value(v, depth + 1)
        return out

    if isinstance(value, list | tuple):
        return [sanitize_value(v, depth + 1) for v in list(value)[:100]]

    if isinstance(value, str | int | float | bool) or value is None:
        if isinstance(value, str) and len(value) > 1000:
            return value[:1000] + "...[truncated]"
        return value

    # Unknown / non-serializable
    return repr(value)[:500]
