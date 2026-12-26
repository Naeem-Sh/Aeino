"""Aeino backend — FastAPI app entrypoint."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from database import engine
from db_roles import check_runtime_db_role
from exception_handlers import register_exception_handlers
from middlewares import register_middlewares
from operations.admin.accounting.router import router as admin_accounting_router
from operations.admin.agreement.router import router as admin_agreement_router
from operations.admin.audit.router import router as admin_audit_router
from operations.admin.audit.writer import start_audit_worker, stop_audit_worker
from operations.admin.auth.router import router as admin_auth_router
from operations.admin.finance.router import router as admin_finance_router
from operations.admin.formula.router import router as admin_formula_router
from operations.admin.host_ceremonies.router import router as admin_host_ceremonies_router
from operations.admin.host_users.router import router as admin_host_users_router
from operations.admin.invitation_pricing.router import router as admin_invitation_pricing_router
from operations.admin.ip_blocklist.router import router as admin_ip_blocklist_router
from operations.admin.legal.router import router as admin_legal_router
from operations.admin.message_template_mgmt.router import router as admin_message_templates_router
from operations.admin.ops.router import router as admin_ops_router
from operations.admin.pricing.router import router as admin_pricing_router
from operations.admin.rbac.router import router as admin_rbac_router
from operations.admin.refund.router import router as admin_refund_router
from operations.admin.settlement_mgmt.router import router as admin_settlement_mgmt_router
from operations.admin.support.router import router as admin_support_router
from operations.admin.suspicious_profile.router import router as admin_risk_router
from operations.admin.system_setting.router import router as admin_settings_router
from operations.admin.theme.router import theme_admin_router, theme_public_router
from operations.admin.users.router import router as admin_users_router
from operations.admin.verification_override.router import (
    read_router as admin_verification_read_router,
)
from operations.admin.verification_override.router import (
    router as admin_verification_override_router,
)
from operations.auth.router import router as auth_router
from operations.bank_card.router import router as bank_card_router
from operations.ceremony.router import router as ceremony_router
from operations.ceremony_report.router import router as ceremony_report_router
from operations.content.router import router as content_router
from operations.gift.router import router as gift_router
from operations.invitation.router import public_router as invitation_public_router
from operations.invitation.router import router as invitation_router
from operations.kyc.router import build_kyc_routers
from operations.legal.router import router as legal_router
from operations.notification.router import router as notification_router
from operations.payment.router import router as payment_router
from operations.profile.gift_history.router import router as profile_gift_history_router
from operations.realtime.publisher import close_realtime_pool
from operations.realtime.router import router as realtime_router
from operations.settlement.router import router as settlement_router
from operations.site_content.router import admin_router as site_content_admin_router
from operations.site_content.router import public_router as site_content_public_router
from operations.support.router import router as support_router
from operations.user.router import router as user_router
from operations.wallet.router import router as wallet_router
from redis_cache import close_redis_pools
from settings import settings, validate_runtime_security

logger = logging.getLogger(__name__)

# Subnet of the compose `web_net`, where the proxy and this app both live —
# see `networks:` in docker-compose.yml. Quoted in the warning below so the
# fix is a copy-paste rather than a lookup.
_WEB_NET_CIDR = "10.11.1.0/24"


def _warn_on_inert_proxy_trust() -> None:
    """Shout if ADMIN_TRUSTED_PROXIES is unset behind a real deployment.

    `net_utils.client_ip()` consults X-Real-IP / X-Forwarded-For only when the
    socket peer is inside a trusted-proxy CIDR — the correct default, since
    those headers are forgeable from anywhere else. But with the setting empty
    every request behind nginx resolves to the *proxy container's* address, and
    three controls degrade without a single error:

      * admin session IP binding never sees a change, so "different IP forces
        re-auth" can never fire
      * every AUDIT_LOG row records the proxy's IP, making the column useless
        for after-the-fact investigation
      * any IP-keyed rate limit becomes global instead of per-client

    None of that is visible from the outside, which is exactly why it needs to
    be loud at boot. Dev runs without a proxy, so it is only a problem when the
    environment says otherwise.
    """
    if settings.environment == "dev" or settings.admin_trusted_proxies.strip():
        return
    logger.warning(
        "ADMIN_TRUSTED_PROXIES is empty in environment=%s. Every request will be "
        "attributed to the reverse proxy's own IP: admin session IP binding is "
        "inert and AUDIT_LOG will record the proxy address instead of the real "
        "client. Set ADMIN_TRUSTED_PROXIES=%s in .backenv "
        "(see docs/deploy/nginx.rtl.md finding B).",
        settings.environment,
        _WEB_NET_CIDR,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    # Fail fast if a non-dev deploy still carries placeholder secrets or ships
    # cookies without the Secure flag — a forgeable key must never reach prod.
    validate_runtime_security()
    # AZ-5: refuse to serve as a login that could change the schema (e.g. the owner).
    await check_runtime_db_role(engine)
    _warn_on_inert_proxy_trust()
    start_audit_worker()
    try:
        yield
    finally:
        await stop_audit_worker()
        await close_redis_pools()
        await close_realtime_pool()


app = FastAPI(
    title="Aeino API",
    version="0.1.0",
    description="Aeino backend — ceremony cash gifts platform",
    lifespan=lifespan,
    docs_url="/api/docs" if settings.environment == "dev" else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.environment == "dev" else None,
)

register_exception_handlers(app)
register_middlewares(app)


# Public host routers
app.include_router(auth_router, prefix="/api/auth", tags=["auth"])

# Support — public (guests + authenticated users); CSRF-exempt like OTP/payment-callback
app.include_router(support_router)
# Ceremony reports — same public/CSRF-exempt surface; guarded by an OTP instead
app.include_router(ceremony_report_router)

# Legal — public, no auth (privacy policy must be readable pre-signup)
app.include_router(legal_router)

# Content — public, no auth (homepage copy, read before signup)
app.include_router(content_router)
app.include_router(site_content_public_router)

# Protected host routers
app.include_router(user_router)
app.include_router(bank_card_router)
app.include_router(ceremony_router)
app.include_router(notification_router)

# Invitation — mixed surface: auth guest list + orders, plus the public
# /payment_return the gateway redirects the host's browser to (ADR 0035).
app.include_router(invitation_router)
app.include_router(invitation_public_router)

# Gift — mixed surface: public /return (gateway redirect) + auth initiate / list / detail
app.include_router(gift_router)

# Payment — mixed surface: public callback (no auth) + mock UI (dev only) + auth status
app.include_router(payment_router)

# Settlement — auth required, host withdrawal requests
app.include_router(settlement_router)

# Wallet — auth required, cross-ceremony balance + unified ledger
app.include_router(wallet_router)

# Profile-scoped endpoints (gift-history consent — ADR 0021)
app.include_router(profile_gift_history_router)

# Realtime SSE — auth required, ceremony event streams
app.include_router(realtime_router)

# KYC — protected initiate/status + public webhook + mock dev endpoint (when kyc_provider=mock)
for _kyc_router in build_kyc_routers():
    app.include_router(_kyc_router)

# Admin routers — every one already has /api/admin/... prefix
app.include_router(admin_auth_router)
app.include_router(admin_rbac_router)
app.include_router(admin_users_router)
app.include_router(admin_audit_router)
app.include_router(admin_formula_router)
app.include_router(admin_pricing_router)
app.include_router(admin_invitation_pricing_router)
app.include_router(admin_accounting_router)
app.include_router(admin_settings_router)
app.include_router(site_content_admin_router)
app.include_router(admin_message_templates_router)
app.include_router(admin_verification_override_router)
app.include_router(admin_verification_read_router)
app.include_router(admin_host_ceremonies_router)
app.include_router(admin_host_users_router)
app.include_router(admin_settlement_mgmt_router)
app.include_router(admin_refund_router)
app.include_router(admin_finance_router)
app.include_router(admin_ops_router)
app.include_router(admin_ip_blocklist_router)
app.include_router(admin_risk_router)
app.include_router(admin_support_router)
app.include_router(admin_legal_router)
app.include_router(admin_agreement_router)
app.include_router(theme_admin_router)

# Public theme CSS — no auth, served to public + dashboard surfaces
app.include_router(theme_public_router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check for orchestration."""
    return {"status": "ok", "env": settings.environment}


@app.get("/api/ping")
async def ping() -> dict[str, str]:
    return {"pong": "true"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)
