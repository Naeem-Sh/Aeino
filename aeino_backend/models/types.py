"""Custom SQLAlchemy column types."""

from typing import Any

from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

from security import decrypt_iban, encrypt_iban


class EncryptedString(TypeDecorator[str]):
    """A string column encrypted at rest, transparently.

    Values are encrypted on write and decrypted on read with the secret_key-
    derived scheme in ``security.py`` — the application always sees plaintext,
    the database only ever holds ciphertext. Decryption is legacy-plaintext
    tolerant, so a column migrated from ``String(26)`` reads correctly before
    any backfill and each row re-encrypts on its next write.

    IMPORTANT: encryption uses a fresh nonce per value, so the same plaintext
    encrypts to different ciphertext each time. A column of this type therefore
    MUST NOT appear in a WHERE/equality filter, a UNIQUE constraint, or an
    index used for lookup — only for at-rest secrecy of display/record fields
    (profile IBAN, settlement IBAN snapshot). Widen the underlying column to at
    least 255 so the base64(nonce + ciphertext) envelope fits.
    """

    impl = String
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return encrypt_iban(str(value))

    def process_result_value(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return decrypt_iban(str(value))
