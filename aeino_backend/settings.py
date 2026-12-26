"""Application settings — loaded from .backenv via Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Env-file resolution — mirrors the cc_fullstack pattern (and the layout already
# documented in the root .gitignore):
#   aeino_backend/.env  → local dev (running `python main.py` directly)
#   <project-root>/.backenv → prod / Docker Compose backend secrets
# Listed dev-first; pydantic-settings gives the LAST file priority, so a root
# .backenv (prod) overrides a stray dev .env when both are present. In Docker,
# Compose injects .backenv as real env vars, which outrank any env file anyway.
# Absolute paths keep resolution independent of the current working directory.
_BACKEND_DIR = Path(__file__).parent
_PROJECT_ROOT = _BACKEND_DIR.parent
_ENV_FILES = (_BACKEND_DIR / ".env", _PROJECT_ROOT / ".backenv")


class Settings(BaseSettings):
    """Strongly-typed application configuration."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Environment — deliberately has NO default (fail-closed): a deploy that forgets
    # ENVIRONMENT must fail to load, not silently select "dev" and skip the boot check.
    environment: Literal["dev", "staging", "prod"]

    # Database — credentials must come from .backenv / aeino_backend/.env (ST3: no creds in code)
    database_url: str = Field(
        default="postgresql+asyncpg://localhost:5432/aeino",
        description="Full async DSN with credentials — set in aeino_backend/.env or .backenv",
    )

    # Integration-test DB — dedicated raw LAN box (set in aeino_backend/.env). When
    # present, conftest uses this instead of deriving aeino_test from database_url,
    # so the destructive create/drop test suite runs on an isolated server, never dev.
    test_database_url: str = Field(
        default="",
        description="Full async DSN for the integration-test DB — set in aeino_backend/.env",
    )

    # Least-privilege login role for api/worker/scheduler (db_roles.py). Read only by
    # migrate.py, which provisions it as the owner; the runtime services receive it
    # through their DATABASE_URL instead.
    app_db_user: str = ""
    app_db_password: str = ""

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_cache_db: int = 1
    redis_socket_timeout_seconds: int = 3
    redis_session_pool_max: int = 20
    redis_cache_pool_max: int = 10

    # Auth
    secret_key: str = Field(default="change-me", min_length=8)
    session_cookie_name: str = "aeino_session"
    host_session_lifetime_days: int = 30
    admin_session_lifetime_hours: int = 8
    mobile_token_lifetime_days: int = 30

    # CSRF
    csrf_header_name: str = "X-CSRF-Token"
    csrf_cookie_name: str = "aeino_csrf"

    # Origins — dev port policy: main = 5176, admin = 5174
    allowed_origins: str = "http://localhost:5176"
    admin_allowed_origins: str = "http://localhost:5174"

    # Cookie security — set False on HTTP-only servers; True once HTTPS is live
    cookie_secure: bool = False

    # Payment gateway
    payment_gateway: Literal["mock", "zarinpal", "idpay", "nextpay"] = "mock"
    mock_gateway_enabled: bool = True
    # Public-facing API base used for building self-referential URLs (mock UI,
    # gateway callback). Leave empty to auto-derive from the incoming request.
    api_base: str = ""

    # Frontend base used for redirects after backend-side flows (e.g. payment
    # callback → /gift/result page). Dev port policy: main = 5176, admin = 5174.
    # In production set to https://aeino.ir.
    frontend_base_url: str = "http://localhost:5176"

    # Admin frontend base used for admin-only links (e.g. activation URLs sent
    # to newly invited admin users). In production set to https://admin.aeino.ir.
    admin_frontend_base_url: str = "http://localhost:5174"

    # KYC
    kyc_provider: Literal["mock", "zarinpal", "idpay"] = "mock"
    # HMAC-SHA256 key used to verify webhook calls from the KYC provider.
    # Must match the shared secret configured at the provider side.
    kyc_webhook_secret: str = Field(
        default="change-me-kyc-webhook-secret-32c",
        min_length=16,
        description="Shared secret for KYC webhook HMAC verification — override in prod",
    )

    # SMS
    sms_provider: Literal["mock", "kavenegar", "melipayamak", "cc_gateway", "sms_ir"] = "mock"
    sms_api_key: str = ""
    sms_sender: str = ""

    # CC Fullstack SMS Gateway (used when sms_provider = "cc_gateway")
    cc_gateway_url: str = ""  # e.g. http://erp_sms_gateway:8001
    cc_gateway_api_key: str = ""

    # sms.ir (used when sms_provider = "sms_ir")
    sms_ir_api_key: str = ""
    sms_ir_template_id: int = 0  # OTP template ID from sms.ir dashboard

    # Global per-IP request rate limit (RateLimitMiddleware). Tier 2 — an
    # operator tuning capacity must not need a code deploy.
    rate_limit_max_requests: int = 100
    rate_limit_window_seconds: int = 60

    # OTP
    otp_length: int = 6
    otp_expiry_seconds: int = 120
    otp_max_attempts: int = 3
    otp_rate_limit_per_hour: int = 5
    otp_hmac_key: str = Field(
        default="change-me-otp-hmac-key-at-least-32c",
        min_length=32,
        description="HMAC-SHA256 key for OTP code storage — override in prod",
    )

    # Realtime SSE
    realtime_heartbeat_interval_seconds: int = 15
    realtime_buffer_max_events: int = 50
    realtime_buffer_ttl_seconds: int = 600
    realtime_max_conns_per_user: int = 3

    # Audit log CSV export — safety cap on rows per export (staff compliance feature).
    # Bounds the query so a wide filter can't OOM/timeout. When an export hits this
    # cap the response carries an X-Export-Truncated header so the staff member knows
    # the file is partial (no silent truncation).
    audit_export_max_rows: int = 10_000

    # Per-ceremony revenue table on the admin finance dashboard. The page fetches
    # the whole period at once so its column filters, sorting and Excel export
    # cover every row rather than one page — which means the query needs a
    # ceiling. On overflow the highest-revenue ceremonies are kept and the
    # response sets `truncated`, so the UI says the table is partial instead of
    # quietly dropping the tail.
    admin_finance_ceremony_rows_max: int = 1_000

    # Trusted reverse-proxy CIDRs — comma-separated list of IPv4/IPv6 networks.
    # Only X-Real-IP / X-Forwarded-For arriving from these networks are trusted
    # for admin session IP binding, audit records and IP-keyed rate limits.
    #
    # For this deployment the value is "10.11.1.0/24" — the compose `web_net`
    # subnet, where both the proxy and this app live (see docker-compose.yml).
    # Empty means no proxy is trusted and the socket peer is used directly,
    # which behind nginx resolves every request to the proxy container: admin
    # IP binding stops working and AUDIT_LOG records the proxy address. main.py
    # logs a warning at startup when that combination is detected outside dev.
    admin_trusted_proxies: str = ""

    # Public ceremony lookup rate-limit (ADR 0021 § P6 — anti-enumeration on /api/ceremonies/public)
    public_ceremony_lookup_window_seconds: int = 60
    public_ceremony_lookup_max_failures: int = 20

    # Public ceremony view cache TTL (seconds). The public page is the highest-traffic
    # guest endpoint; a short cache absorbs QR/link bursts. Safe to serve slightly stale:
    # the gift-creation endpoint re-validates ceremony status server-side, so a stale
    # "published" view can never route a gift to a non-active ceremony. 0 = disable cache.
    public_ceremony_cache_ttl_seconds: int = 60

    # HTTP client timeouts — configurable per outbound service (RL3: no hardcoded literals)
    expo_push_timeout_seconds: float = 10.0
    sms_provider_timeout_seconds: float = 20.0
    cc_gateway_timeout_seconds: float = 30.0


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


# ─────────────────────── production security preflight ───────────────────────
#
# Every secret below ships with a placeholder default so `dev` boots with zero
# configuration. That convenience is a liability the moment it survives into a
# real deployment: a session-signing / OTP-HMAC / webhook secret that is a
# publicly-known string in this repo lets anyone forge sessions, precompute OTP
# hashes, or spoof provider webhooks. `cookie_secure=False` ships the session
# cookie over any non-TLS hop. None of that raises an error on its own — which
# is exactly why boot must refuse to come up rather than fail silently.

# Placeholder secret prefixes/values that must never reach staging or prod.
_INSECURE_SECRET_MARKERS = ("change-me", "changeme", "secret", "test", "example")


def _is_insecure_secret(value: str) -> bool:
    v = value.strip().lower()
    return (not v) or any(v.startswith(m) or v == m for m in _INSECURE_SECRET_MARKERS)


def validate_runtime_security(cfg: Settings | None = None) -> None:
    """Refuse to boot a non-dev environment with insecure defaults.

    Called at application startup (see ``main.py`` lifespan). In ``dev`` it is a
    no-op so local development needs no secret configuration. In ``staging`` /
    ``prod`` it raises ``RuntimeError`` listing every unset/placeholder secret,
    so a mis-provisioned deploy fails loudly at boot instead of running with a
    forgeable key.
    """
    cfg = cfg or settings
    if cfg.environment == "dev":
        return

    problems: list[str] = []
    if _is_insecure_secret(cfg.secret_key):
        problems.append("SECRET_KEY is unset or a known placeholder")
    if _is_insecure_secret(cfg.otp_hmac_key):
        problems.append("OTP_HMAC_KEY is unset or a known placeholder")
    # The KYC webhook secret only guards a real provider's callbacks; with the
    # mock provider there is no external caller to spoof.
    if cfg.kyc_provider != "mock" and _is_insecure_secret(cfg.kyc_webhook_secret):
        problems.append("KYC_WEBHOOK_SECRET is unset or a known placeholder")
    if not cfg.cookie_secure:
        problems.append("COOKIE_SECURE must be true outside dev (TLS is required)")
    if "*" in cfg.allowed_origins or "*" in cfg.admin_allowed_origins:
        problems.append("ALLOWED_ORIGINS / ADMIN_ALLOWED_ORIGINS must not contain a wildcard")

    if problems:
        raise RuntimeError(
            "Insecure configuration for environment="
            f"{cfg.environment}: " + "; ".join(problems) + ". Set these in .backenv "
            "before deploying — refusing to start with forgeable secrets."
        )
