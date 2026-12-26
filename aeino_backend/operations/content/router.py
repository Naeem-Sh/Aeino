"""Public router for marketing-copy content.

GET /api/content/landing — PUBLIC, no auth. Read-only homepage copy; guests
hit this before they have a session.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session

from .schema import LandingContentOut
from .service import svc_get_landing_content

router = APIRouter(prefix="/api/content", tags=["content"])


@router.get("/landing", response_model=LandingContentOut)
async def get_landing_content(
    db: AsyncSession = Depends(get_db_session),
) -> LandingContentOut:
    return await svc_get_landing_content(db)
