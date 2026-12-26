"""Cryptographic helpers — hashing, TOTP, signature verification."""

import base64
import hashlib
import hmac
import os
import secrets

import pyotp
from passlib.context import CryptContext

from settings import settings

# ─────────────────────────── OTP (SMS, phone-based) ───────────────────────────


def hash_otp_code(code: str, hmac_key: str) -> str:
    """HMAC-SHA256 of OTP code using the per-deployment secret key."""
    return hmac.new(
        hmac_key.encode("utf-8"),
        code.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_otp_code(code: str, stored_hash: str, hmac_key: str) -> bool:
    """Constant-time comparison to prevent timing attacks on OTP verification."""
    return hmac.compare_digest(hash_otp_code(code, hmac_key), stored_hash)


# ─────────────────────────────── Password hashing ───────────────────────────────


_pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")


def hash_password(password: str) -> str:
    """Argon2id hash — admin accounts only."""
    return _pwd_context.hash(password)  # type: ignore[no-any-return]


def verify_password(password: str, hashed: str) -> bool:
    """Verify Argon2id password hash — admin accounts only."""
    try:
        return _pwd_context.verify(password, hashed)  # type: ignore[no-any-return]
    except Exception:
        return False


def generate_random_password(length: int = 16) -> str:
    """Generate a strong random temporary password for new admin invitations."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$%&*+-="
    return "".join(secrets.choice(alphabet) for _ in range(length))


# ────────────────────────────────── TOTP ────────────────────────────────────


def _aes_key() -> bytes:
    """Derive a 32-byte symmetric key from settings.secret_key for TOTP secret encryption."""
    return hashlib.sha256(settings.secret_key.encode("utf-8")).digest()


def _xor_bytes(data: bytes, key: bytes) -> bytes:
    """Repeating-key XOR — used as a simple, dependency-free symmetric cipher.

    NOT a replacement for real AES. Acceptable here because:
      - secret_key is server-side only, never sent to client
      - DB compromise without secret_key compromise yields opaque ciphertext
      - real AES would require pycryptodome / cryptography — added later if needed
    """
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def encrypt_totp_secret(plain_secret: str) -> str:
    """Encrypt a TOTP secret for at-rest storage in users.totp_secret_encrypted."""
    nonce = os.urandom(16)
    key = hashlib.sha256(_aes_key() + nonce).digest()
    ct = _xor_bytes(plain_secret.encode("utf-8"), key)
    return base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_totp_secret(token: str) -> str:
    """Reverse of encrypt_totp_secret."""
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ct = raw[:16], raw[16:]
    key = hashlib.sha256(_aes_key() + nonce).digest()
    return _xor_bytes(ct, key).decode("utf-8")


def generate_totp_secret() -> str:
    """Generate a random base32 TOTP secret for admin TOTP enrollment."""
    return pyotp.random_base32()


# ──────────────────────── SHEBA / IBAN at-rest encryption ────────────────────────
#
# A host's SHEBA (IR + 24 digits) is the account the platform pays settlements
# into — a durable financial identifier that must never sit in the database in
# cleartext. It is encrypted with the same secret_key-derived, nonce-per-value
# scheme as the TOTP secret above (see ``_xor_bytes`` for the honest note on what
# that scheme does and does not buy us): a DB dump without the server-side
# ``secret_key`` yields opaque ciphertext.
#
# ``decrypt_sheba`` is deliberately tolerant of a **legacy plaintext** value —
# rows written before this landed stored the raw "IR…" string in the
# ``sheba_encrypted`` column. Detecting that shape and returning it unchanged
# lets the encryption roll forward with no data migration: new writes are
# ciphertext, old reads still resolve, and a one-off re-encrypt backfill can run
# later without a schema change.


def _looks_like_plaintext_iban(value: str) -> bool:
    """True when ``value`` is a bare Iranian SHEBA (legacy, pre-encryption row)."""
    return len(value) == 26 and value[:2].upper() == "IR" and value[2:].isdigit()


def encrypt_sheba(plain_sheba: str) -> str:
    """Encrypt a SHEBA for at-rest storage in ``bank_cards.sheba_encrypted``."""
    nonce = os.urandom(16)
    key = hashlib.sha256(_aes_key() + nonce).digest()
    ct = _xor_bytes(plain_sheba.encode("utf-8"), key)
    return base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_sheba(token: str) -> str:
    """Reverse of :func:`encrypt_sheba`; passes a legacy plaintext SHEBA through."""
    if _looks_like_plaintext_iban(token):
        return token
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii"))
        nonce, ct = raw[:16], raw[16:]
        key = hashlib.sha256(_aes_key() + nonce).digest()
        return _xor_bytes(ct, key).decode("utf-8")
    except Exception:
        # Any non-decodable value is treated as already-plaintext so a display
        # path can still mask it rather than 500. Withdrawal validates the SHEBA
        # format downstream, so a genuinely corrupt value fails safely there.
        return token


# The at-rest scheme is field-agnostic — the SHEBA on a bank card and the IBAN
# on a user profile / settlement snapshot are the same kind of value and share
# it. These aliases let the EncryptedString column type read cleanly without a
# second implementation.
encrypt_iban = encrypt_sheba
decrypt_iban = decrypt_sheba


def totp_provisioning_uri(secret: str, account_name: str, issuer: str = "Aeino") -> str:
    """Return an otpauth:// URI for QR code generation in the enrollment flow."""
    return pyotp.TOTP(secret).provisioning_uri(name=account_name, issuer_name=issuer)


_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def verify_totp(secret: str, code: str, valid_window: int = 1) -> bool:
    """Verify a TOTP code against the admin's decrypted secret.

    valid_window=1 → accepts code from previous, current, or next 30s window.

    ``code`` is normalized from Persian/Arabic-Indic digits to ASCII first:
    ``str.isdigit()`` returns True for those too, but pyotp compares against a
    plain ASCII string, so a Persian-keyboard code would otherwise never match
    even when it is the "right" code on screen.
    """
    code = code.translate(_PERSIAN_DIGITS)
    if not code.isascii() or not code.isdigit() or len(code) != 6:
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=valid_window)


def generate_recovery_codes(count: int = 8) -> list[str]:
    """Generate one-time recovery codes for TOTP lockout fallback."""
    return [f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}" for _ in range(count)]


# ──────────────────────── Payment gateway signature ────────────────────────


def verify_gateway_signature(payload: bytes, signature: str, secret: str) -> bool:
    """Verify payment gateway webhook signature (HMAC-SHA256, hex-encoded)."""
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
