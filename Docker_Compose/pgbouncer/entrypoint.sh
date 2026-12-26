#!/bin/sh
# PgBouncer entrypoint — generates config from env vars at container startup.
#
# Reads POSTGRES_USER / POSTGRES_PASSWORD / POSTGRES_DB (the Aeino root .env
# convention shared with the postgres container) and maps them to the
# POSTGRESQL_* names that the rest of this script uses. POSTGRESQL_* are still
# honored if set directly, so existing setups don't break.
set -eu

POSTGRESQL_HOST="${POSTGRESQL_HOST:-postgres}"
POSTGRESQL_PORT="${POSTGRESQL_PORT:-5432}"
POSTGRESQL_USERNAME="${POSTGRESQL_USERNAME:-${POSTGRES_USER:-}}"
POSTGRESQL_PASSWORD="${POSTGRESQL_PASSWORD:-${POSTGRES_PASSWORD:-}}"
POSTGRESQL_DATABASE="${POSTGRESQL_DATABASE:-${POSTGRES_DB:-}}"

: "${POSTGRESQL_USERNAME:?POSTGRESQL_USERNAME or POSTGRES_USER is required}"
: "${POSTGRESQL_PASSWORD:?POSTGRESQL_PASSWORD or POSTGRES_PASSWORD is required}"
: "${POSTGRESQL_DATABASE:?POSTGRESQL_DATABASE or POSTGRES_DB is required}"
PGBOUNCER_PORT="${PGBOUNCER_PORT:-5432}"
PGBOUNCER_POOL_MODE="${PGBOUNCER_POOL_MODE:-transaction}"
PGBOUNCER_MAX_CLIENT_CONN="${PGBOUNCER_MAX_CLIENT_CONN:-200}"
PGBOUNCER_DEFAULT_POOL_SIZE="${PGBOUNCER_DEFAULT_POOL_SIZE:-20}"
PGBOUNCER_MIN_POOL_SIZE="${PGBOUNCER_MIN_POOL_SIZE:-2}"
PGBOUNCER_RESERVE_POOL_SIZE="${PGBOUNCER_RESERVE_POOL_SIZE:-5}"
PGBOUNCER_MAX_DB_CONNECTIONS="${PGBOUNCER_MAX_DB_CONNECTIONS:-50}"
PGBOUNCER_SERVER_IDLE_TIMEOUT="${PGBOUNCER_SERVER_IDLE_TIMEOUT:-600}"
PGBOUNCER_IGNORE_STARTUP_PARAMETERS="${PGBOUNCER_IGNORE_STARTUP_PARAMETERS:-extra_float_digits}"

cat > /tmp/userlist.txt << EOF
"${POSTGRESQL_USERNAME}" "${POSTGRESQL_PASSWORD}"
EOF
chmod 600 /tmp/userlist.txt

cat > /tmp/pgbouncer.ini << EOF
[databases]
${POSTGRESQL_DATABASE} = host=${POSTGRESQL_HOST} port=${POSTGRESQL_PORT} dbname=${POSTGRESQL_DATABASE}

[pgbouncer]
listen_addr           = 0.0.0.0
listen_port           = ${PGBOUNCER_PORT}

auth_type             = md5
auth_file             = /tmp/userlist.txt

pool_mode             = ${PGBOUNCER_POOL_MODE}
max_client_conn       = ${PGBOUNCER_MAX_CLIENT_CONN}
default_pool_size     = ${PGBOUNCER_DEFAULT_POOL_SIZE}
min_pool_size         = ${PGBOUNCER_MIN_POOL_SIZE}
reserve_pool_size     = ${PGBOUNCER_RESERVE_POOL_SIZE}
max_db_connections    = ${PGBOUNCER_MAX_DB_CONNECTIONS}
server_idle_timeout   = ${PGBOUNCER_SERVER_IDLE_TIMEOUT}

# asyncpg prepared statement cleanup (required in transaction mode)
server_reset_query    = DEALLOCATE ALL

ignore_startup_parameters = ${PGBOUNCER_IGNORE_STARTUP_PARAMETERS}

logfile               =
syslog                = 0
log_connections       = 0
log_disconnections    = 0

pidfile               = /tmp/pgbouncer.pid
EOF

# Clear any stale pidfile left behind by an ungraceful kill (OOM, SIGKILL, host
# reboot). PID 1 in this container IS pgbouncer, so no second instance can exist
# — a surviving pidfile is ALWAYS stale. Without this, `restart: unless-stopped`
# restarts the same container with the same writable layer, pgbouncer sees the
# old pidfile and dies with "FATAL pidfile exists, another instance running?"
# on every attempt — an unrecoverable crash loop that takes the DB pool (and so
# the whole API) down until someone force-recreates the container by hand.
rm -f /tmp/pgbouncer.pid

echo "[pgbouncer] Config written — starting..."
exec pgbouncer /tmp/pgbouncer.ini
