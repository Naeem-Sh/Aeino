#!/bin/bash
# ─── Aeino SSL Setup Script ────────────────────────────────────────────────────
# Provisions / expands Let's Encrypt certificates for aeino.ir, www.aeino.ir,
# admin.aeino.ir and installs a systemd auto-renewal timer.
#
# SSL is baked into the base docker-compose.yml (there is NO overlay file). The
# proxy always loads proxy-ssl.conf, which references the cert, chain and dhparam
# files at startup. Consequences this script handles:
#
#   * Fresh server (no cert yet): nginx would crash before it can serve the ACME
#     challenge → chicken-and-egg. We lay down a 1-day self-signed DUMMY cert +
#     dhparam so nginx boots, bring the stack up (nginx now serves
#     /.well-known/acme-challenge/ on :80 from the certbot_webroot volume), then
#     replace the dummy with a real Let's Encrypt cert via webroot.
#   * Existing managed cert: we skip the dummy and just EXPAND the domain set
#     (e.g. adding admin.aeino.ir to a cert that only had aeino.ir).
#
# The certbot service in docker-compose.yml has a keep-alive entrypoint (sleep
# loop) so the renewal timer can reach it — so every one-off certbot call MUST
# override the entrypoint back to `certbot` (see certbot_run()).
#
# Usage (from project root or Docker_Compose/):
#   sudo bash Docker_Compose/setup-ssl.sh

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

ok()   { echo -e "${GREEN}✓ $1${NC}"; }
err()  { echo -e "${RED}✗ $1${NC}"; }
warn() { echo -e "${YELLOW}⚠ $1${NC}"; }
info() { echo -e "${BLUE}ℹ $1${NC}"; }
hdr()  { echo -e "\n${BLUE}══════════════════════════════════════${NC}"; echo -e "${BLUE}  $1${NC}"; echo -e "${BLUE}══════════════════════════════════════${NC}"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Docker Compose names volumes "<project>_<volume>". Project name defaults to the
# lowercased project-root basename (overridable via COMPOSE_PROJECT_NAME).
PROJECT_NAME="${COMPOSE_PROJECT_NAME:-$(basename "$PROJECT_ROOT" | tr '[:upper:]' '[:lower:]')}"
VOL_CERTS="${PROJECT_NAME}_certbot_certs"

if [ "$EUID" -ne 0 ]; then
    err "Run as root: sudo bash Docker_Compose/setup-ssl.sh"
    exit 1
fi

cd "$PROJECT_ROOT"

# ── Helpers ────────────────────────────────────────────────────────────────────
# Run certbot, overriding the service's keep-alive entrypoint.
certbot_run() { docker compose run --rm --entrypoint certbot certbot "$@"; }
# Run a throwaway alpine container with the certs volume mounted.
le_alpine()   { docker run --rm -v "${VOL_CERTS}:/etc/letsencrypt" alpine "$@"; }
le_openssl()  { docker run --rm -v "${VOL_CERTS}:/etc/letsencrypt" alpine/openssl "$@"; }

clear
hdr "Aeino — SSL Setup"
echo ""
info "Provisions / expands TLS certificates for:"
echo "    aeino.ir  |  www.aeino.ir  |  admin.aeino.ir"
echo ""

# ── Step 1: collect input ─────────────────────────────────────────────────────
hdr "Step 1: Configuration"
read -p "Primary domain (default: aeino.ir): " PRIMARY_DOMAIN
PRIMARY_DOMAIN="${PRIMARY_DOMAIN:-aeino.ir}"

read -p "Email for Let's Encrypt notifications: " EMAIL
[ -z "$EMAIL" ] && err "Email is required" && exit 1

read -p "Use staging certificates for testing? (y/N): " STAGING
STAGING="${STAGING:-n}"

# Canonical domain set. www + admin only — do NOT add a subdomain whose DNS does
# not resolve to this server, or the whole certbot run fails.
ALL_DOMAINS="$PRIMARY_DOMAIN www.$PRIMARY_DOMAIN admin.$PRIMARY_DOMAIN"

echo ""
info "Domains: $ALL_DOMAINS"
info "Email:   $EMAIL"
[[ "$STAGING" =~ ^[Yy]$ ]] && warn "Staging mode — certificates will NOT be trusted by browsers"
echo ""
read -p "Continue? (y/N): " CONFIRM
[[ ! "$CONFIRM" =~ ^[Yy]$ ]] && warn "Cancelled" && exit 0

# ── Step 2: DNS check ─────────────────────────────────────────────────────────
hdr "Step 2: DNS Verification"
SERVER_IP=$(curl -s --max-time 5 ifconfig.me || echo "")
for d in $ALL_DOMAINS; do
    RESOLVED=$(dig +short "$d" | head -n1 || true)
    if [ -z "$RESOLVED" ]; then
        warn "$d — no DNS resolution (not pointing to this server yet?)"
    elif [ -n "$SERVER_IP" ] && [ "$RESOLVED" != "$SERVER_IP" ]; then
        warn "$d → $RESOLVED (server IP: $SERVER_IP — may not have propagated)"
    else
        ok "$d → $RESOLVED"
    fi
done

echo ""
read -p "All DNS looks correct? Continue? (y/N): " DNS_OK
[[ ! "$DNS_OK" =~ ^[Yy]$ ]] && warn "Cancelled — fix DNS first, then re-run" && exit 0

# ── Step 3: firewall ──────────────────────────────────────────────────────────
hdr "Step 3: Firewall"
if command -v ufw &>/dev/null; then
    ufw allow 80/tcp  && ok "Port 80 allowed (ufw)" || warn "ufw allow 80 — check manually"
    ufw allow 443/tcp && ok "Port 443 allowed (ufw)" || warn "ufw allow 443 — check manually"
elif command -v firewall-cmd &>/dev/null; then
    firewall-cmd --permanent --add-port=80/tcp --add-port=443/tcp
    firewall-cmd --reload
    ok "Ports 80 and 443 allowed (firewalld)"
else
    warn "No firewall detected — ensure ports 80 and 443 are open in your cloud security group"
fi

# ── Step 4: detect mode (bootstrap vs expand) ─────────────────────────────────
hdr "Step 4: Detect Certificate State"
# A certbot-managed lineage has a renewal config. If present → real cert exists,
# nginx can already boot, we only need to expand. If absent → fresh/dummy.
if le_alpine test -f "/etc/letsencrypt/renewal/$PRIMARY_DOMAIN.conf"; then
    MODE="expand"
    ok "Managed certificate found (renewal/$PRIMARY_DOMAIN.conf) — EXPAND mode"
    info "Will add any missing domains (e.g. admin.$PRIMARY_DOMAIN) to the cert."
else
    MODE="bootstrap"
    warn "No managed certificate — BOOTSTRAP mode (dummy cert so nginx can boot)"
fi

# ── Step 5: ensure dhparam + (bootstrap) dummy cert exist BEFORE nginx starts ──
hdr "Step 5: Pre-flight Cert Files (so proxy-ssl.conf can load)"
if ! le_alpine test -f /etc/letsencrypt/ssl-dhparams.pem; then
    info "Generating DH parameters (2048-bit, ~1 min)..."
    le_openssl dhparam -out /etc/letsencrypt/ssl-dhparams.pem 2048 \
        && ok "DH parameters written" \
        || { err "DH parameter generation failed"; exit 1; }
else
    ok "DH parameters already present"
fi

if [ "$MODE" = "bootstrap" ]; then
    info "Creating 1-day self-signed dummy cert at live/$PRIMARY_DOMAIN/ ..."
    le_alpine mkdir -p "/etc/letsencrypt/live/$PRIMARY_DOMAIN"
    le_openssl req -x509 -nodes -newkey rsa:2048 -days 1 \
        -keyout "/etc/letsencrypt/live/$PRIMARY_DOMAIN/privkey.pem" \
        -out    "/etc/letsencrypt/live/$PRIMARY_DOMAIN/fullchain.pem" \
        -subj   "/CN=$PRIMARY_DOMAIN"
    # proxy-ssl.conf uses ssl_trusted_certificate live/.../chain.pem for OCSP.
    le_alpine cp "/etc/letsencrypt/live/$PRIMARY_DOMAIN/fullchain.pem" \
                 "/etc/letsencrypt/live/$PRIMARY_DOMAIN/chain.pem"
    ok "Dummy cert in place"
fi

# ── Step 6: start the stack (SSL is baked into base — no overlay) ──────────────
hdr "Step 6: Start Stack"
docker compose up -d
sleep 5
docker compose ps | grep -i proxy | grep -qi "up\|running\|healthy" \
    && ok "Proxy is running (serving ACME challenge on :80)" \
    || { err "Proxy failed to start"; docker compose logs --tail=40 proxy; exit 1; }

# ── Step 7: obtain / expand the real certificate via webroot ───────────────────
hdr "Step 7: Obtain / Expand Let's Encrypt Certificate"
# In bootstrap mode the dummy must be removed so certbot writes a fresh managed
# lineage. Guarded: only delete when no renewal conf exists (never nuke a real cert).
if [ "$MODE" = "bootstrap" ]; then
    if ! le_alpine test -f "/etc/letsencrypt/renewal/$PRIMARY_DOMAIN.conf"; then
        info "Removing dummy cert before real issuance..."
        le_alpine rm -rf "/etc/letsencrypt/live/$PRIMARY_DOMAIN" \
                         "/etc/letsencrypt/archive/$PRIMARY_DOMAIN" \
                         "/etc/letsencrypt/renewal/$PRIMARY_DOMAIN.conf"
    fi
fi

CB_FLAGS="certonly --webroot --webroot-path=/var/www/certbot --cert-name $PRIMARY_DOMAIN"
CB_FLAGS="$CB_FLAGS --email $EMAIL --agree-tos --no-eff-email --non-interactive --expand"
for d in $ALL_DOMAINS; do
    CB_FLAGS="$CB_FLAGS -d $d"
done
[[ "$STAGING" =~ ^[Yy]$ ]] && CB_FLAGS="$CB_FLAGS --staging"

info "Running: certbot $CB_FLAGS"
certbot_run $CB_FLAGS \
    && ok "Certificate obtained / expanded!" \
    || { err "Certificate acquisition failed — check DNS and Let's Encrypt rate limits"; exit 1; }

# ── Step 8: reload nginx to pick up the new cert ──────────────────────────────
hdr "Step 8: Reload Proxy"
docker compose exec -T proxy nginx -s reload \
    && ok "nginx reloaded with new certificate" \
    || { warn "nginx -s reload failed — doing a full proxy restart"; docker compose restart proxy; }

# ── Step 9: test HTTPS ─────────────────────────────────────────────────────────
hdr "Step 9: Test"
sleep 3
for d in $ALL_DOMAINS; do
    HTTP_CODE=$(curl -k -s -o /dev/null -w "%{http_code}" "https://$d/" --max-time 5 || echo "000")
    if [[ "$HTTP_CODE" =~ ^[23] ]]; then
        ok "https://$d → HTTP $HTTP_CODE"
    else
        warn "https://$d → HTTP $HTTP_CODE (may need a moment)"
    fi
done

# ── Step 10: auto-renewal systemd timer ───────────────────────────────────────
hdr "Step 10: Auto-Renewal Timer"
cat > /etc/systemd/system/aeino-certbot-renew.service <<EOF
[Unit]
Description=Aeino — Let's Encrypt Certificate Renewal
After=docker.service
Requires=docker.service

[Service]
Type=oneshot
WorkingDirectory=$PROJECT_ROOT
# certbot service has a keep-alive entrypoint — override it to run the real CLI.
ExecStart=/usr/bin/docker compose run --rm --entrypoint certbot certbot renew --quiet
ExecStartPost=/usr/bin/docker compose exec -T proxy nginx -s reload
EOF

cat > /etc/systemd/system/aeino-certbot-renew.timer <<EOF
[Unit]
Description=Renew Aeino TLS certificates twice daily

[Timer]
OnCalendar=*-*-* 00,12:00:00
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable aeino-certbot-renew.timer
systemctl start aeino-certbot-renew.timer
ok "Auto-renewal timer: aeino-certbot-renew.timer (00:00 and 12:00 daily ±1h jitter)"

# ── Done ─────────────────────────────────────────────────────────────────────
hdr "Done!"
echo ""
ok "TLS configured for: $ALL_DOMAINS"
echo ""
info "Verify grade:   https://www.ssllabs.com/ssltest/analyze.html?d=$PRIMARY_DOMAIN"
info "List certs:     docker compose run --rm --entrypoint certbot certbot certificates"
info "Check renewal:  systemctl status aeino-certbot-renew.timer"
echo ""
[[ "$STAGING" =~ ^[Yy]$ ]] && warn "You used STAGING certs — run again and answer N for production certificates"
