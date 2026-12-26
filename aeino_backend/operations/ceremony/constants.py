"""Ceremony module constants — Tier 3 (change requires a redeploy)."""

# Short-code generation
SHORT_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no O/0/I/1 confusion
SHORT_CODE_BASE_LEN = 6
SHORT_CODE_FALLBACK_LEN = 8

# Slug generation
SLUG_MAX_LEN = 50
SLUG_GENERATION_MAX_TRIES = 10
