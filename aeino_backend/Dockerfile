# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13

# ── Build stage: compile C extensions into a venv ────────────────────
FROM python:${PYTHON_VERSION}-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    ccache \
    libc6-dev \
    libffi-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /venv
ENV PATH="/venv/bin:$PATH"

COPY requirements.txt .
# Use the OFFICIAL PyPI — never an unverified mirror (supply-chain risk on
# crypto/auth packages). Solve IR connectivity via proxy or VPN, not mirror.
#
# Override at build time:
#   docker compose build --build-arg HTTPS_PROXY=http://host.docker.internal:7890 api
#   docker compose build --build-arg HTTPS_PROXY=socks5h://172.17.0.1:1080 api
ARG HTTP_PROXY
ARG HTTPS_PROXY
ARG NO_PROXY=localhost,127.0.0.1
ENV HTTP_PROXY=${HTTP_PROXY} \
    HTTPS_PROXY=${HTTPS_PROXY} \
    NO_PROXY=${NO_PROXY}
RUN --mount=type=cache,target=/root/.cache/pip \
    --mount=type=cache,target=/root/.ccache \
    CC="ccache gcc" CCACHE_DIR=/root/.ccache \
    pip install \
        --timeout 60 \
        --retries 5 \
        -r requirements.txt
# Unset proxy in the final layer so the runtime image doesn't carry it
ENV HTTP_PROXY= HTTPS_PROXY= NO_PROXY=

# ── Runtime stage: no build tools, non-root user ─────────────────────
FROM python:${PYTHON_VERSION}-slim AS runtime

RUN apt-get update && apt-get install -y --no-install-recommends \
    libffi8 \
    curl \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/venv/bin:$PATH"

COPY --from=builder /venv /venv

WORKDIR /app
COPY . .

RUN addgroup --system --gid 1001 appgroup \
    && adduser --system --uid 1001 --ingroup appgroup --no-create-home appuser

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -sf http://localhost:8000/health || exit 1

# Production: gunicorn manages uvicorn (ASGI) workers — adds worker
# recycling, a timeout watchdog, and graceful drain on deploy that bare
# uvicorn lacks. Tunables live in gunicorn_conf.py (env-overridable).
# Local dev runs `uvicorn --reload` directly, never through Docker.
CMD ["gunicorn", "main:app", "-c", "gunicorn_conf.py"]
