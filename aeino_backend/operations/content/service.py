"""Service layer for public marketing-copy content."""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from .schema import LandingContentOut

logger = logging.getLogger(__name__)

# Mirrors the "landing.*" seeds in admin/system_setting/service.py::_DEFAULTS —
# the fallback for a DB that has not been seeded yet.
_DEFAULT_LANDING: dict[str, str] = {
    "tagline": "به رسم  ، قدیم به سبک جدید",
    "description": "پلتفرم پرداخت الکترونیکی هدایا و همیاری  جشن عروسی و مراسم یادبود",
    "cta_host": "ورود",
    "cta_guest": "پرداخت همیاری",
    "cta_guest_desc": "کد مراسم دارید؟",
    "modes_title": "برای هر آیینی",
    "mode_festive_title": "جشن و شادی",
    "mode_festive_desc": "جشن عروسی، نامزدی، تولد — هدایا با محبت و به نام فرستنده ثبت می‌شوند",
    "mode_somber_title": "یادبود و همدردی",
    "mode_somber_desc": "مجلس ترحیم و مراسم عزاداری — یادبود با احترام و آرامش ثبت می‌شود",
    "how_title": "چطور کار می‌کند؟",
    "step1_title": "مراسم بسازید",
    "step1_desc": "در ۲ دقیقه صفحه مراسم خود را بسازید",
    "step2_title": "لینک بفرستید",
    "step2_desc": "لینک یا QR کد را با مهمانان به اشتراک بگذارید",
    "step3_title": "هدایا دریافت کنید",
    "step3_desc": "هدایا مستقیم به حساب شما واریز می‌شود",
    "trust_secure": "پرداخت امن",
    "trust_secure_note": "پرداخت از طریق درگاه معتبر بانکی",
}


async def svc_get_landing_content(db: AsyncSession) -> LandingContentOut:
    """Return the public homepage copy from the Content Studio store (site_content),
    falling back to the seed defaults. Reads are sequential — one AsyncSession
    cannot serve concurrent queries (see the async-session concurrency standard)."""
    from operations.site_content.service import svc_content_value

    values = {
        field: await svc_content_value(db, f"landing.{field}", default)
        for field, default in _DEFAULT_LANDING.items()
    }
    return LandingContentOut(**values)
