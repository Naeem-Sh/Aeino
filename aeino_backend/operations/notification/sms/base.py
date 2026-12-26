"""Abstract base for SMS providers.

Two methods every provider must implement:

  - send_otp(phone, code)
        Specialised for OTP — the provider formats the code into a recognised
        OTP template (Iranian carriers require this for high-deliverability
        OTP routes).

  - send_text(phone, body) -> provider_ref | None
        Generic dispatch for transactional notifications (gift receipts).
        Returns the provider's message ID for log persistence; may return
        None if the provider does not assign one.
"""

from abc import ABC, abstractmethod


class SmsProvider(ABC):
    """Interface all SMS provider adapters must implement."""

    @abstractmethod
    async def send_otp(self, phone: str, code: str) -> None:
        """Send a 6-digit OTP code to the given E.164 phone number."""

    @abstractmethod
    async def send_text(self, phone: str, body: str) -> str | None:
        """Send an arbitrary text message. Returns provider_ref for log persistence."""
