"""Redis stream event publishing for the payment module.

The payment module emits one event when a PaymentTransaction reaches a
terminal state. Consumers (currently the gift module — TBD) subscribe
to ``payment_events`` and update their own tables.

XADD with MAXLEN ~ trims the stream so dropped/idle consumers don't
cause unbounded growth. ~ allows Redis to delete in batches for speed.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from redis_cache import get_session_redis

logger = logging.getLogger(__name__)

PAYMENT_STREAM = "payment_events"
_STREAM_MAXLEN = 10_000


async def publish_payment_event(event: str, data: dict[str, Any]) -> None:
    """Append a payment event to the Redis stream. Failure is logged, not raised.

    A Redis outage must NOT cause the HTTP callback to 500 — the transaction
    is already persisted, so a missed event will be reconciled by ops later.
    """
    payload: dict[str, str] = {
        "event": event,
        "emitted_at": datetime.now(UTC).isoformat(),
        "data": json.dumps(data, default=str, ensure_ascii=False),
    }
    try:
        r = get_session_redis()
        await r.xadd(PAYMENT_STREAM, payload, maxlen=_STREAM_MAXLEN, approximate=True)
    except Exception as err:
        logger.warning(
            "Failed to publish %s to %s: %s — event lost, ops reconcile required",
            event,
            PAYMENT_STREAM,
            err,
        )
