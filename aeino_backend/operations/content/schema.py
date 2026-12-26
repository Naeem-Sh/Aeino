"""Pydantic schemas for public marketing-copy content."""

from pydantic import BaseModel


class LandingContentOut(BaseModel):
    """Homepage hero/marketing copy — every field is a SYSTEM_SETTING (tier 1)
    so the slogan and CTAs can change without a deploy. Fallback values in the
    frontend mirror the ``landing.*`` seeds in system_setting/service.py so the
    page renders complete, correct wording even before this query resolves."""

    tagline: str
    description: str
    cta_host: str
    cta_guest: str
    cta_guest_desc: str
    modes_title: str
    mode_festive_title: str
    mode_festive_desc: str
    mode_somber_title: str
    mode_somber_desc: str
    how_title: str
    step1_title: str
    step1_desc: str
    step2_title: str
    step2_desc: str
    step3_title: str
    step3_desc: str
    trust_secure: str
    trust_secure_note: str
