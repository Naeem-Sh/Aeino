"""Admin ops router — /api/admin/ops/*."""

import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from operations.admin.auth.dependencies import get_admin_user
from operations.payment.client import PaymentClient
from settings import settings

from .schema import GatewayHealthResult, GatewayStatusOut

router = APIRouter(
    prefix="/api/admin/ops",
    tags=["admin.ops"],
    dependencies=[Depends(get_admin_user)],
)


@router.get("/gateway-status", response_model=GatewayStatusOut)
async def get_gateway_status() -> GatewayStatusOut:
    """Return live health of configured payment gateways (concurrent probes)."""
    active_gateway = settings.payment_gateway
    gateways = list({active_gateway, "mock"})

    async def _probe(gateway_name: str) -> GatewayHealthResult:
        client = PaymentClient(gateway=gateway_name)
        now_iso = datetime.now(tz=UTC).isoformat()
        try:
            result = await asyncio.wait_for(client.health(), timeout=10.0)
            # health() returns {gateway_name, status, latency_ms, last_checked}
            return GatewayHealthResult(**result)
        except TimeoutError:
            return GatewayHealthResult(
                gateway_name=gateway_name,
                status="down",
                latency_ms=None,
                last_checked=now_iso,
            )
        except Exception:
            return GatewayHealthResult(
                gateway_name=gateway_name,
                status="degraded",
                latency_ms=None,
                last_checked=now_iso,
            )

    results = await asyncio.gather(*[_probe(g) for g in gateways])
    return GatewayStatusOut(gateways=list(results))
