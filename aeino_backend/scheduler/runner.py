"""Scheduler entrypoint — separate container.

Runs a simple in-process tick loop. Each registered job has a
``run_once()`` coroutine + a static interval in seconds. The loop fires
each job on its own cadence; jobs are expected to be self-contained (own
DB session, swallow errors so a single failure doesn't kill the loop).

Adding a new job:

  1. Drop a ``run_once()`` async function in ``scheduler/jobs/<name>.py``.
  2. Register it in ``_JOBS`` below with the desired interval.

The container is restarted by Compose on failure, so a top-level crash is
recoverable. Audit-writer is started here too because jobs use it.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from database import engine
from db_roles import check_runtime_db_role
from operations.admin.audit.writer import (
    start_audit_worker,
    stop_audit_worker,
)
from scheduler.jobs import (
    cleanup_expired_otps,
    close_expired_gift_windows,
    close_no_gift_ceremonies,
    daily_balance_snapshot,
    dispatch_invitations,
    expire_pending_ceremonies,
    poll_kyc_status,
    retry_failed_notifications,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(name)s  %(message)s",
)
log = logging.getLogger("scheduler")

# Job intervals — Tier 3 constants (change requires a redeploy; not a
# stakeholder-facing parameter so env/SYSTEM_SETTING would add complexity
# without real benefit).
_INTERVAL_EXPIRE_PENDING_CEREMONIES: int = 3600  # 1 hour
_INTERVAL_CLEANUP_EXPIRED_OTPS: int = 3600  # 1 hour
_INTERVAL_RETRY_FAILED_NOTIFICATIONS: int = 300  # 5 minutes
_INTERVAL_DAILY_BALANCE_SNAPSHOT: int = 86_400  # 24 hours
_INTERVAL_POLL_KYC_STATUS: int = 3600  # 1 hour
# Deliberately far tighter than the other jobs. This one only corrects the
# *label* — the money is already stopped at the deadline by the request-time
# guard (ADR 0028) — but a host watching their ceremony still show «منتشر شده»
# an hour after it stopped taking gifts would reasonably read that as a bug.
# The sweep is an index scan on `gifts_close_at`, so a 60s tick is cheap.
_INTERVAL_CLOSE_EXPIRED_GIFT_WINDOWS: int = 60  # 1 minute
# The host has just paid and is watching the page for their invitations to go
# out, so the first tick after payment has to be quick. Each pass is a bounded
# indexed query that returns nothing at all when no order is in flight, which
# is the normal case.
_INTERVAL_DISPATCH_INVITATIONS: int = 30  # 30 seconds
# ADR 0040 — this rule is week-scale (default 7 days), not deadline-to-the-
# second like the gift window above, so it shares the other jobs' 1-hour
# cadence rather than the 60s tick.
_INTERVAL_CLOSE_NO_GIFT_CEREMONIES: int = 3600  # 1 hour


@dataclass
class Job:
    name: str
    interval_seconds: int
    run: Callable[[], Awaitable[object]]
    _next_run: float = 0.0


_JOBS: list[Job] = [
    Job(
        name="expire_pending_ceremonies",
        interval_seconds=_INTERVAL_EXPIRE_PENDING_CEREMONIES,
        run=expire_pending_ceremonies.run_once,
    ),
    Job(
        name="close_expired_gift_windows",
        interval_seconds=_INTERVAL_CLOSE_EXPIRED_GIFT_WINDOWS,
        run=close_expired_gift_windows.run_once,
    ),
    Job(
        name="close_no_gift_ceremonies",
        interval_seconds=_INTERVAL_CLOSE_NO_GIFT_CEREMONIES,
        run=close_no_gift_ceremonies.run_once,
    ),
    Job(
        name="cleanup_expired_otps",
        interval_seconds=_INTERVAL_CLEANUP_EXPIRED_OTPS,
        run=cleanup_expired_otps.run_once,
    ),
    Job(
        name="retry_failed_notifications",
        interval_seconds=_INTERVAL_RETRY_FAILED_NOTIFICATIONS,
        run=retry_failed_notifications.run_once,
    ),
    Job(
        name="daily_balance_snapshot",
        interval_seconds=_INTERVAL_DAILY_BALANCE_SNAPSHOT,
        run=daily_balance_snapshot.run_once,
    ),
    Job(
        name="poll_kyc_status",
        interval_seconds=_INTERVAL_POLL_KYC_STATUS,
        run=poll_kyc_status.run_once,
    ),
    Job(
        name="dispatch_invitations",
        interval_seconds=_INTERVAL_DISPATCH_INVITATIONS,
        run=dispatch_invitations.run_once,
    ),
]


async def _run_job(job: Job) -> None:
    started = time.perf_counter()
    try:
        result = await job.run()
        elapsed = time.perf_counter() - started
        log.info("job=%s ok elapsed=%.2fs result=%r", job.name, elapsed, result)
    except Exception as err:
        elapsed = time.perf_counter() - started
        log.exception("job=%s failed elapsed=%.2fs err=%s", job.name, elapsed, err)


async def _loop() -> None:
    now = time.monotonic()
    for j in _JOBS:
        # Fire each job once on startup so a fresh container drains backlog.
        j._next_run = now

    while True:
        now = time.monotonic()
        for j in _JOBS:
            if now >= j._next_run:
                await _run_job(j)
                j._next_run = time.monotonic() + j.interval_seconds
        # Sleep until the soonest next-run, capped at 30s so we react
        # promptly if the system clock jumps or a job changes interval.
        soonest = min((j._next_run - time.monotonic() for j in _JOBS), default=30.0)
        await asyncio.sleep(max(1.0, min(soonest, 30.0)))


async def _main() -> None:
    # AZ-5: refuse to run jobs as a login that could change the schema.
    await check_runtime_db_role(engine)
    start_audit_worker()
    log.info("scheduler starting — %d job(s) registered", len(_JOBS))
    try:
        await _loop()
    finally:
        await stop_audit_worker()


if __name__ == "__main__":
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        log.info("scheduler stopped (keyboard interrupt)")
