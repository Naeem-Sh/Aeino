"""Gunicorn configuration for the Aeino API container.

Gunicorn acts as the process MANAGER; each worker is a uvicorn event loop
(ASGI). This gives us mature worker-lifecycle features that bare
`uvicorn --workers` lacks: periodic worker recycling (memory-leak guard),
a per-request timeout watchdog, and graceful drain on deploy.

All tunables are environment-overridable (Configuration Discipline tier 2).
The defaults in THIS file stay conservative (2 workers, sized for a bare
cpus=1.0/memory=512m container). The production deployment opts into more via
docker-compose.yml's `api` service — 4 workers + preload + a 768m limit — so a
copy of this file with default limits can never OOM. Do NOT raise
GUNICORN_WORKERS without also raising the container memory limit in the same
change — each ASGI worker loads the full app (~70-90MB); the practical way to
run more workers cheaply is to turn on preload (below), which shares the app
image across workers via copy-on-write.
"""

import os

# ── Binding ──────────────────────────────────────────────────────────
bind = os.environ.get("GUNICORN_BIND", "0.0.0.0:8000")

# ── Workers ──────────────────────────────────────────────────────────
# ASGI workers are async event loops — each handles many concurrent
# connections, so worker count tracks available CPU, not connection count.
# With cpus=1.0 the useful ceiling is ~2; the workload is IO-bound
# (DB, Redis, IPG HTTP) so extra workers mostly add memory pressure.
workers = int(os.environ.get("GUNICORN_WORKERS", "2"))
worker_class = "uvicorn_worker.UvicornWorker"

# ── Preload (opt-in) ─────────────────────────────────────────────────
# WITHOUT preload every worker imports the whole app independently and they
# contend for the container's single-CPU quota during boot; the same import is
# also re-paid on every max_requests recycle.
#
# WITH preload the app is imported ONCE in the arbiter and workers are fork()ed
# from it: boot becomes independent of `workers`, recycling a worker is a fork
# rather than a re-import, and resident memory drops via copy-on-write. That COW
# saving is what makes running 4 workers on this box cheap — the production
# deployment sets GUNICORN_PRELOAD=true + GUNICORN_WORKERS=4 in docker-compose.yml.
#
# OFF by default so it stays a one-line toggle (and rollback) without rebuilding
# the image.
#
# SAFETY: forking is only sound because nothing in this app opens a socket at
# import time — database.py's create_async_engine builds the engine WITHOUT
# connecting, and the Redis clients (redis_cache.py, operations/realtime/*) are
# module-level `None` with lazy `from_url` getters, so every real connection is
# made after the fork, inside the worker's own event loop via the FastAPI
# lifespan. What would NOT be fork-safe is a background thread started at import
# (e.g. a Sentry/OpenTelemetry exporter). Aeino runs neither today, so there is
# deliberately NO post_fork() hook here. If you ever add such a background
# thread, you MUST re-arm it in a post_fork(server, worker) — see
# cc_fullstack/cc_backend/gunicorn_conf.py for the reference pattern.
preload_app = os.environ.get("GUNICORN_PRELOAD", "").strip().lower() == "true"

# ── Memory-leak guard ────────────────────────────────────────────────
# Recycle each worker after N requests (+ jitter to avoid all workers
# restarting at once). Caps the blast radius of any slow leak in the
# IPG client / SQLAlchemy sessions.
#
# This is only cheap when preload_app is ON: a recycled worker then re-forks
# from the arbiter's already-imported image instead of re-importing the app. If
# you ever run WITHOUT preload, set GUNICORN_MAX_REQUESTS=0 to disable recycling
# so a recycle does not stall a worker on re-import mid-traffic.
max_requests = int(os.environ.get("GUNICORN_MAX_REQUESTS", "1000"))
max_requests_jitter = int(os.environ.get("GUNICORN_MAX_REQUESTS_JITTER", "50"))

# ── Timeouts ─────────────────────────────────────────────────────────
# `timeout`: kill + replace a worker stuck longer than this (e.g. a hung
# IPG call or a runaway query). `graceful_timeout`: on deploy/reload,
# how long to let in-flight requests (a payment webhook) drain first.
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "60"))
graceful_timeout = int(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.environ.get("GUNICORN_KEEPALIVE", "5"))

# ── Read-only root filesystem ────────────────────────────────────────
# The container runs with read_only: true; only /tmp is a writable tmpfs.
# Gunicorn writes per-worker heartbeat files here.
worker_tmp_dir = os.environ.get("GUNICORN_WORKER_TMP_DIR", "/tmp")  # noqa: S108 — the only writable tmpfs in the read-only container

# ── Logging ──────────────────────────────────────────────────────────
accesslog = "-"  # stdout — collected by the container runtime
errorlog = "-"  # stderr
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")
