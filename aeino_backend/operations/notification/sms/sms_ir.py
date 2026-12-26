"""sms.ir OTP provider.

Verify endpoint: POST https://api.sms.ir/v1/send/verify
Required env vars:
    SMS_IR_API_KEY      — API key from sms.ir dashboard
    SMS_IR_TEMPLATE_ID  — OTP template ID from sms.ir dashboard (integer)
"""

import logging
from datetime import datetime

import httpx

from .base import SmsProvider

_VERIFY_URL = "https://api.sms.ir/v1/send/verify"
logger = logging.getLogger(__name__)


def _normalize_phone(phone: str) -> str:
    """Normalize to the 11-digit 09xxxxxxxxx format expected by sms.ir.

    Accepts +989121234567, 989121234567, 09121234567.
    """
    digits = phone.lstrip("+")
    if digits.startswith("98"):
        digits = "0" + digits[2:]
    if not digits.startswith("0"):
        digits = "0" + digits
    return digits


class SmsIrProvider(SmsProvider):
    def __init__(self, api_key: str, template_id: int, timeout: float = 20.0) -> None:
        if not api_key:
            raise ValueError("SMS_IR_API_KEY must be set to use SmsIrProvider")
        if not template_id:
            raise ValueError("SMS_IR_TEMPLATE_ID must be set to use SmsIrProvider")
        self._api_key = api_key
        self._template_id = template_id
        self._timeout = timeout

    async def send_otp(self, phone: str, code: str) -> None:
        normalized = _normalize_phone(phone)
        date_str = datetime.now().strftime("%Y/%m/%d %H:%M")
        payload = {
            "mobile": normalized,
            "templateId": self._template_id,
            "parameters": [
                {"name": "OTP", "value": code},
                {"name": "DATE", "value": date_str},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/plain",
            "x-api-key": self._api_key,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(_VERIFY_URL, json=payload, headers=headers)
            if response.status_code not in (200, 201):
                raise RuntimeError(f"sms.ir HTTP {response.status_code}: {response.text[:200]}")
            logger.info("OTP sent via sms.ir [phone=%s]", normalized)
        except httpx.TimeoutException as exc:
            raise RuntimeError("sms.ir timeout — OTP not sent") from exc
        except httpx.ConnectError as exc:
            raise RuntimeError("Cannot connect to sms.ir — check network") from exc

    async def send_text(self, phone: str, body: str) -> str | None:
        # sms.ir bulk send requires a dedicated line number (شماره خط).
        # Implement with POST https://api.sms.ir/v1/send/bulk when ready.
        raise NotImplementedError(
            "sms.ir bulk/text send is not yet configured — "
            "set SMS_PROVIDER=mock for non-OTP messages or wire the bulk endpoint"
        )
