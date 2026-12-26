# PgBouncer — Alpine-based connection pooler for Aeino
# Config generated at startup from environment variables (see entrypoint.sh).
FROM alpine:3.21

RUN apk add --no-cache pgbouncer \
    && (id pgbouncer >/dev/null 2>&1 || adduser -D -S -s /sbin/nologin pgbouncer)

COPY --chmod=755 entrypoint.sh /entrypoint.sh

USER pgbouncer

EXPOSE 5432

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=10 \
    CMD nc -w1 127.0.0.1 5432 </dev/null || exit 1

ENTRYPOINT ["/entrypoint.sh"]
