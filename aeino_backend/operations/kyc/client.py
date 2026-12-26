"""KycClient facade — the *only* symbol external modules should import.

Usage (from settlement service):

    from operations.kyc.client import KycClient

    await KycClient.require_verified(db, user_id=current_user.id)
    # Raises 403 KYC_NOT_VERIFIED if the host has not completed KYC.

Per ADR 0013, no module outside operations.kyc may import crud / service /
models directly. This facade keeps the public surface minimal and lets us
swap the KYC provider by editing settings.kyc_provider alone.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from .service import svc_require_kyc_verified


class KycClient:
    """Static-method facade for cross-module KYC checks."""

    @staticmethod
    async def require_verified(db: AsyncSession, *, user_id: int) -> None:
        """Raise 403 KYC_NOT_VERIFIED if the user has not passed KYC.

        Call this at the top of any settlement / withdrawal service function
        before performing any payout operation.
        """
        await svc_require_kyc_verified(db, user_id)
