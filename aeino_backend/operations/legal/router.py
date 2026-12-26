"""Public router for the legal module.

GET /api/legal/privacy_policy — PUBLIC, no auth. Same trust level as the
ceremony hosting agreement (/api/ceremonies/legal_terms): sanitized legal
copy that must be readable before a user signs up or hosts anything.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session

from .schema import PrivacyPolicyOut
from .service import svc_get_active_privacy_policy

router = APIRouter(prefix="/api/legal", tags=["legal"])


@router.get("/privacy_policy", response_model=PrivacyPolicyOut)
async def get_privacy_policy(
    db: AsyncSession = Depends(get_db_session),
) -> PrivacyPolicyOut:
    return await svc_get_active_privacy_policy(db)
