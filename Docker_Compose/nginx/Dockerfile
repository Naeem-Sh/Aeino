# syntax=docker/dockerfile:1
##############################################
# Aeino Edge Reverse Proxy — Dockerfile (WAF)
#
# Base: owasp/modsecurity-crs:nginx-alpine-lts
#   - nginx (official Alpine build) + ngx_http_modsecurity_module (loaded by
#     the base nginx.conf)
#   - libmodsecurity3 (ModSecurity v3)
#   - OWASP Core Rule Set (CRS)
#
# Role in the stack:
#   Public 80/443  →  WAF inspection  →  frontend-public / frontend-admin / api
#   All upstream containers have NO public ports.
#
# Why a built image instead of `nginx:1.27-alpine`:
#   The WAF engine (libmodsecurity + CRS) must be present in the image. We keep
#   Aeino's existing server config (subdomain routing + runtime DNS resolver +
#   444 catch-all) by MOUNTING proxy-ssl.conf as a volume — only the WAF engine,
#   rule overrides, and the admin IP allowlist are baked in here.
#
# IMPORTANT — how the WAF is actually engaged:
#   The base image loads the module but does NOT set `modsecurity on;` at the
#   http level; in the stock image that directive ships inside the includes that
#   only the default site template pulls in. We delete that template (below) and
#   supply our own server config, so the `modsecurity on;` +
#   `modsecurity_rules_file /etc/modsecurity.d/setup.conf;` directives are added
#   explicitly in proxy.conf / proxy-ssl.conf (http context). Without those two
#   lines the WAF is loaded but inspects nothing — see the WAF guide.
#
# Engine mode / audit / body limits are driven by MODSEC_* env vars set on the
# `proxy` service in docker-compose.yml (DetectionOnly first, then On).
##############################################
# Pinned to a specific LTS tag (not the floating `:nginx-alpine-lts`) so rebuilds
# are reproducible and supply-chain drift is opt-in. Bump deliberately after
# reviewing the CRS / nginx changelog.
FROM owasp/modsecurity-crs:4.25.0-nginx-alpine-lts

# The base image (CRS v4) runs ROOTLESS — its final USER is `nginx`, so a `RUN`
# step that touches root-owned paths under /etc/nginx fails with "Permission
# denied". Switch to root for the build-time edits, then restore `nginx` so the
# container still runs unprivileged at runtime (it binds 80/443 via the
# NET_BIND_SERVICE cap granted in docker-compose.yml).
USER root

# Remove the base image's catch-all site template. Aeino supplies its own server
# config (mounted at /etc/nginx/conf.d/default.conf). Leaving the template would
# make the entrypoint try to render it onto our read-only bind mount and fail.
RUN rm -f /etc/nginx/templates/conf.d/default.conf.template

# Aeino-specific ModSecurity tuning. Copied to the TEMPLATE path the base image
# expects (`modsecurity-override.conf.template`) so the entrypoint runs envsubst
# on it and writes /etc/modsecurity.d/modsecurity-override.conf, which setup.conf
# Includes after the CRS rules. (The stock override file is intentionally empty —
# this is the documented place for user exclusions.)
COPY modsecurity-override.conf.template /etc/nginx/templates/modsecurity.d/modsecurity-override.conf.template

# Admin IP allowlist — baked in so it cannot be modified via host filesystem
# access + `nginx -s reload`. Any change requires a full image rebuild, which
# creates a git-trackable audit trail. See Docker_Compose/nginx/admin_allowlist.conf.
# Prefixed 00_ so it loads before aeino.conf (alphabetical include order).
COPY admin_allowlist.conf /etc/nginx/conf.d/00_admin_allowlist.conf

# Run the master process as root. Required so nginx can read the Let's Encrypt
# private key (archive/*/privkey.pem is mode 0600, owner root) and bind 80/443.
# nginx drops its WORKER processes to a non-root user (via the SETUID/SETGID caps
# in docker-compose.yml), so the attacker-facing request handling stays
# unprivileged — the standard, safe nginx model and what Aeino's prior plain
# nginx proxy did. Fully-rootless would force making the 0600-root key group/
# world-readable, which is a worse trade for a TLS private key.
USER root

EXPOSE 80 443

# Healthcheck hits the unrestricted /health location exposed by proxy*.conf.
# wget is part of busybox in the alpine base — no extra package needed.
# Host: localhost (a name, not 127.0.0.1) so the check doesn't trip CRS 920350
# "Host header is a numeric IP" once the WAF engine is switched to blocking mode.
# (docker-compose.yml overrides this with the same flag — keep them in sync.)
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null --header='Host: localhost' http://127.0.0.1/health || exit 1
