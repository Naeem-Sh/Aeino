"""Background worker entrypoint — separate container.

Consumes Redis streams and runs jobs. Implementation lands per ADR 0011 module
design (notification job is the first to be built).
"""

import asyncio
import logging

from database import engine
from db_roles import check_runtime_db_role

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger("worker")


async def _main() -> None:
    # AZ-5: refuse to start as a login that could change the schema, before any job runs.
    await check_runtime_db_role(engine)
    log.info("Worker starting — waiting for jobs (no jobs configured yet)")
    # No jobs yet: idle until the container is stopped.
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main())
