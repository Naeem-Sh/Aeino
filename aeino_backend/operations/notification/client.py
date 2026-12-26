"""NotificationClient facade — entry point for all notification dispatch.

Module-internal consumers (gift service, auth service) import this single
class and call its high-level methods. The concrete SMS provider is chosen
lazily based on ``settings.sms_provider`` so we never hold an HTTP client
that we don't end up using.
"""

from settings import settings

from .sms.base import SmsProvider


def _get_sms_provider() -> SmsProvider:
    if settings.sms_provider == "mock":
        from .sms.mock import MockSmsProvider

        return MockSmsProvider()
    if settings.sms_provider == "cc_gateway":
        from .sms.cc_gateway import CcGatewaySmsProvider

        return CcGatewaySmsProvider(
            gateway_url=settings.cc_gateway_url,
            api_key=settings.cc_gateway_api_key,
            timeout=settings.cc_gateway_timeout_seconds,
        )
    if settings.sms_provider == "sms_ir":
        from .sms.sms_ir import SmsIrProvider

        return SmsIrProvider(
            api_key=settings.sms_ir_api_key,
            template_id=settings.sms_ir_template_id,
            timeout=settings.sms_provider_timeout_seconds,
        )
    raise NotImplementedError(f"SMS provider '{settings.sms_provider}' not implemented yet")


class NotificationClient:
    """Thin facade used by service layer to send notifications."""

    async def send_otp(self, phone: str, code: str) -> None:
        """Dispatch an OTP SMS via the configured provider."""
        provider = _get_sms_provider()
        await provider.send_otp(phone, code)

    async def send_text(self, *, phone: str, body: str) -> str | None:
        """Dispatch a transactional SMS (gift receipts).

        Returns the provider's message id when available (useful for log
        reconciliation) or None when the provider doesn't assign one.
        """
        provider = _get_sms_provider()
        return await provider.send_text(phone, body)
