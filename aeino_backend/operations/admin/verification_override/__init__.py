"""Admin manual-override endpoints for the three placeholder verifications
(ADR 0020): host identity, death inquiry, and SHEBA owner match.

The host wizard sets the corresponding ``*_verified_at`` timestamp via a UI
toggle (placeholder until NIO/Shaparak adapters land). When the toggle is
wrong (host typo, mistaken click, partner-down workaround) an admin with the
``verification_override.can_edit`` permission flag can manually stamp or
clear the same fields. Every override is recorded in ``audit_logs`` with a
required reason string so the trail is non-repudiable.
"""
