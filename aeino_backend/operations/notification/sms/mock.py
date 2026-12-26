"""Mock SMS provider — prints to stdout and stores in memory for dev/test."""

import secrets

import structlog

from .base import SmsProvider

log = structlog.get_logger()

_inbox: list[dict[str, str]] = []


class MockSmsProvider(SmsProvider):
    """Logs every SMS to stdout and keeps the latest entries in an in-process inbox.

    The inbox is purely for dev debugging — production runs CcGatewaySmsProvider
    or another concrete provider.
    """

    async def send_otp(self, phone: str, code: str) -> None:
        _inbox.append({"phone": phone, "code": code, "kind": "otp"})
        log.info("mock_sms.otp_sent", phone=phone, code=code)

    async def send_text(self, phone: str, body: str) -> str | None:
        _inbox.append({"phone": phone, "body": body, "kind": "text"})
        log.info("mock_sms.text_sent", phone=phone, body_preview=body[:50])
        return "mock-" + secrets.token_hex(6)


def get_mock_inbox() -> list[dict[str, str]]:
    """Return all SMSes sent since process start (dev/test only)."""
    return _inbox
