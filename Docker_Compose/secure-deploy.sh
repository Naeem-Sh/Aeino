#!/bin/bash
# ─── Aeino Secure Deployment Script ───────────────────────────────────────────
# Locks down all secret env files to root:root 600, creates data directories,
# and optionally manages the Docker Compose stack.
#
# Usage (from Docker_Compose/ or project root):
#   sudo bash Docker_Compose/secure-deploy.sh [up|down|restart|status]
#
# Default (no argument): apply permissions only.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# All env files that contain secrets
# Root layout (consolidated 2026-05-24):
#   .env     — infra creds for postgres + pgbouncer + redis (read by Docker Compose
#              and as env_file by both data services)
#   .backenv — backend secrets (api / worker / scheduler / migrate containers)
# Older split (.dbenv, .pgbenv) was removed — pgbouncer entrypoint now reads
# POSTGRES_* names with POSTGRESQL_* fallback.
ENV_FILES=(
    "$PROJECT_ROOT/.env"
    "$PROJECT_ROOT/.backenv"
    "$PROJECT_ROOT/aeino_frontend/.env"
    "$PROJECT_ROOT/aeino_admin_frontend/.env"
)

# ── Root check ────────────────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]]; then
    echo "ERROR: This script must be run as root (sudo bash Docker_Compose/secure-deploy.sh)"
    exit 1
fi

# ── Lock env files ────────────────────────────────────────────────────────────
echo "==> Securing env files ..."
for f in "${ENV_FILES[@]}"; do
    if [[ -f "$f" ]]; then
        chown root:root "$f"
        chmod 600 "$f"
        echo "    [OK]   $f → 600 root:root"
    else
        echo "    [SKIP] $f (not found — copy from .env.example and fill in)"
    fi
done

# Warn if any required env files are still missing.
# Frontend .env files MUST exist before `docker compose build` because Vite
# bakes VITE_* vars into the bundle at build time — a missing .env produces
# a broken bundle (undefined VITE_NESHAN_API_KEY, etc.) with no runtime warning.
MISSING=0
for f in \
    "$PROJECT_ROOT/.env" \
    "$PROJECT_ROOT/.backenv" \
    "$PROJECT_ROOT/aeino_frontend/.env" \
    "$PROJECT_ROOT/aeino_admin_frontend/.env"; do
    if [[ ! -f "$f" ]]; then
        echo ""
        echo "  WARNING: $f is missing!"
        echo "  Create it and fill in secrets (see CLAUDE.md § Environment Files)."
        MISSING=1
    fi
done
[[ $MISSING -eq 1 ]] && echo ""

# ── Data directories ──────────────────────────────────────────────────────────
# These hold Docker named-volume bind mounts for postgres + redis persistence
# and any future file uploads. Created on first deploy; Docker compose volumes
# manage the actual data paths, but pre-creating with correct permissions
# prevents Docker from creating them as root:root 755.
echo "==> Creating data directories under /opt/aeino ..."
DATA_DIRS=(
    "/opt/aeino/postgres"
    "/opt/aeino/redis"
)
for d in "${DATA_DIRS[@]}"; do
    if [[ ! -d "$d" ]]; then
        mkdir -p "$d"
        echo "    [CREATED] $d"
    else
        echo "    [EXISTS]  $d"
    fi
    chmod 750 "$d"
done
chmod 750 /opt/aeino 2>/dev/null || true
echo "    [OK] /opt/aeino → 750"

# ── Compose action ────────────────────────────────────────────────────────────
ACTION="${1:-}"
cd "$PROJECT_ROOT"

# SSL is baked into the base docker-compose.yml (proxy always loads
# proxy-ssl.conf, certbot service is part of the base stack). There is no
# overlay file — a single `docker compose up -d` brings up the full TLS stack.
# Run setup-ssl.sh once to provision/expand the Let's Encrypt certificate.

case "$ACTION" in
    up)
        echo "==> Starting Aeino stack ..."
        docker compose up -d --build
        echo "==> Stack is up. Check status:"
        docker compose ps ;;
    down)
        echo "==> Stopping Aeino stack ..."
        docker compose down ;;
    restart)
        echo "==> Restarting Aeino stack ..."
        docker compose restart
        docker compose ps ;;
    status)
        echo "==> Service status:"
        docker compose ps ;;
    "")
        echo "==> Permissions applied."
        echo "    Run with 'up' to start: sudo bash $0 up" ;;
    *)
        echo "Unknown action: $ACTION"
        echo "Usage: $0 [up|down|restart|status]"
        exit 1 ;;
esac

echo "==> Done."
