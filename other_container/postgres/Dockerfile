# syntax=docker/dockerfile:1
# Aeino — PostgreSQL 16 (Alpine-based, hardened)

FROM postgres:16-alpine

LABEL maintainer="Aeino"

# ── Fix UID/GID to match ubuntu/postgres (999) ───────────────────
RUN apk add --no-cache shadow \
    && existing_gid_owner=$(getent group  999 | cut -d: -f1) \
    && existing_uid_owner=$(getent passwd 999 | cut -d: -f1) \
    && [ -n "$existing_gid_owner" ] && groupmod -g 9999 "$existing_gid_owner" || true \
    && [ -n "$existing_uid_owner" ] && usermod  -u 9999 "$existing_uid_owner" || true \
    && groupmod -g 999 postgres \
    && usermod  -u 999 postgres \
    && chown -R postgres:postgres /var/lib/postgresql

# ── Create /etc/postgresql/ explicitly ──────────────────────────
RUN install -d -m 750 -o postgres -g postgres /etc/postgresql

# ── Copy custom performance + security configs ──────────────────
COPY --chown=postgres:postgres --chmod=640 postgresql.conf /etc/postgresql/postgresql.conf
COPY --chown=postgres:postgres --chmod=640 pg_hba.conf     /etc/postgresql/pg_hba.conf

CMD ["postgres", "-c", "config_file=/etc/postgresql/postgresql.conf"]
