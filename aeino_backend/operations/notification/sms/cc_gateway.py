"""
CC Fullstack SMS Gateway provider.

Calls the shared cc_fullstack erp_sms_gateway microservice via HTTP.
Use this provider when Aeino and cc_fullstack run on the same Docker host
and share a common Docker network (see CC_GATEWAY_URL in .env).

Docker networking requirement:
  Both the Aeino API container and the cc_fullstack erp_sms_gateway container
  must be on a shared external Docker network. See SMS_GATEWAY_GUIDE for setup.
"""

import logging

import httpx

from .base import SmsProvider

logger = logging.getLogger(__name__)

_GATEWAY_KEY_HEADER = "X-Gateway-Key"


class CcGatewaySmsProvider(SmsProvider):
    """
    Adapter for the cc_fullstack erp_sms_gateway microservice.

    Calls POST /send (synchronous — waits for modem confirmation) which is
    correct for OTP use-cases where the user is waiting. The same endpoint is
    used for transactional notifications (gift receipts) — bulk-async via
    /send/bulk is not yet wired up.
    """

    def __init__(self, gateway_url: str, api_key: str, timeout: float = 30.0) -> None:
        if not gateway_url:
            raise ValueError("CC_GATEWAY_URL must be set to use CcGatewaySmsProvider")
        if not api_key:
            raise ValueError("CC_GATEWAY_API_KEY must be set to use CcGatewaySmsProvider")
        self._url = gateway_url.rstrip("/") + "/send"
        self._api_key = api_key
        self._timeout = timeout

    async def send_otp(self, phone: str, code: str) -> None:
        """Send OTP via cc_fullstack SMS gateway (synchronous /send)."""
        message = f"کد تأیید ورود: {code}\nاین کد ۲ دقیقه معتبر است."
        await self._post(phone=phone, message=message)

    async def send_text(self, phone: str, body: str) -> str | None:
        """Send an arbitrary text. Returns the gateway's message_id when present."""
        return await self._post(phone=phone, message=body)

    async def _post(self, *, phone: str, message: str) -> str | None:
        """Shared transport — POST to gateway /send and translate response."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    self._url,
                    json={"phone": phone, "message": message},
                    headers={_GATEWAY_KEY_HEADER: self._api_key},
                )

            if response.status_code != 200:
                raise RuntimeError(f"Gateway HTTP {response.status_code}: {response.text[:200]}")
            data = response.json()
            if not data.get("success"):
                raise RuntimeError(f"Gateway rejected SMS: {data.get('error', 'unknown error')}")
            message_id = data.get("message_id")
            logger.info("SMS sent via cc_gateway [job=%s]", message_id or "?")
            return None if message_id is None else str(message_id)

        except httpx.TimeoutException as exc:
            raise RuntimeError("CC Gateway timeout — SMS not sent") from exc
        except httpx.ConnectError as exc:
            raise RuntimeError(
                "Cannot connect to CC Gateway — check CC_GATEWAY_URL and Docker network"
            ) from exc
