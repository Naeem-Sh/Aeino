"""Network utility helpers shared across routers.

Single source of truth for "who is the client" and for "which front-end origin
may we redirect this browser back to". Every IP-derived security
decision (rate-limit keys, IP blocklist, admin session binding, audit/login
records) MUST go through :func:`client_ip` — never parse ``X-Forwarded-For``
inline, because the naive ``split(",")[0]`` reads the *client-supplied*
(spoofable) token and defeats the very control it feeds.
"""

import ipaddress
from urllib.parse import urlparse

from fastapi import Request

from settings import settings

_Net = ipaddress.IPv4Network | ipaddress.IPv6Network


def _trusted_nets() -> list[_Net]:
    nets: list[_Net] = []
    for cidr in settings.admin_trusted_proxies.split(","):
        cidr = cidr.strip()
        if not cidr:
            continue
        try:
            nets.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:  # invalid CIDR in config — skip silently
            pass
    return nets


def client_ip(request: Request) -> str:
    """Return the real client IP, trusting proxy headers only from a trusted proxy.

    Topology: a single nginx edge fronts every surface. It sets ``X-Real-IP`` to
    the raw socket ``$remote_addr`` (overwrite semantics — any client-supplied
    ``X-Real-IP`` is discarded) and *appends* the socket address to
    ``X-Forwarded-For`` via ``$proxy_add_x_forwarded_for``.

    Two consequences dictate the logic below:

    * ``X-Real-IP`` is the only header the client cannot forge — nginx replaces
      it wholesale — so it is the trusted anchor.
    * The **leftmost** ``X-Forwarded-For`` token is whatever the client sent; it
      is attacker-controlled and must never be trusted. The nginx-appended real
      hop is the **rightmost** token, so that is the fallback (not the leftmost).

    Headers are consulted only when the immediate socket peer is inside a
    trusted-proxy CIDR. If someone reaches the backend directly (peer not in the
    trusted set), the headers are forgeable and we use the socket address.
    """
    client_host = request.client.host if request.client else "unknown"
    nets = _trusted_nets()
    if not nets:
        # No proxy trust configured (e.g. local dev with no nginx) — the socket
        # peer is the only thing we can believe.
        return client_host

    try:
        peer = ipaddress.ip_address(client_host)
    except ValueError:  # malformed socket host — cannot verify the peer, don't trust headers
        return client_host
    if not any(peer in net for net in nets):
        # Direct hit on the backend — proxy headers are attacker-controlled.
        return client_host

    real_ip = request.headers.get("x-real-ip")
    if real_ip and real_ip.strip():
        return real_ip.strip()

    # Fallback if a proxy location ever omits X-Real-IP: take the rightmost
    # (nginx-appended) hop, never the spoofable leftmost token.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return client_host


# ─────────────── front-end origin for gateway-return redirects ───────────────


def _allowed_frontend_origins() -> set[str]:
    return {o.strip().rstrip("/") for o in settings.allowed_origins.split(",") if o.strip()}


def resolve_return_origin(request: Request) -> str | None:
    """The front-end origin this request came from, when we may redirect to it.

    A payment flow leaves the SPA, walks through the gateway, and comes back via
    a server-side redirect. Building that redirect from the fixed
    ``settings.frontend_base_url`` strands the user whenever the origin they were
    browsing differs from it — `127.0.0.1` vs `localhost` in dev, a LAN IP while
    testing on a phone, a staging hostname — because the session cookie is scoped
    to the host they started on. They land logged-out and get bounced to /login
    instead of their ceremony or gift receipt.

    Returning the browser's own origin fixes all of those. It is honored only
    when allow-listed (an arbitrary echoed Origin would be an open redirect); in
    ``dev`` any origin the request actually carries is accepted, mirroring
    AdminOriginCheckMiddleware's dev_mode. ``None`` ⇒ caller falls back to
    ``settings.frontend_base_url``.
    """
    origin = request.headers.get("origin")
    if not origin:
        referer = request.headers.get("referer")
        if referer:
            parsed = urlparse(referer)
            if parsed.scheme and parsed.netloc:
                origin = f"{parsed.scheme}://{parsed.netloc}"
    if not origin:
        return None
    origin = origin.rstrip("/")
    if settings.environment == "dev" or origin in _allowed_frontend_origins():
        return origin
    return None


def frontend_base(return_origin: str | None) -> str:
    """Base URL for a gateway-return redirect — the user's own origin when we
    recorded a usable one, otherwise the configured front-end host.

    Re-validates: the stored value is only trusted if it would still pass
    :func:`resolve_return_origin`'s allow-list today.
    """
    if return_origin and (
        settings.environment == "dev" or return_origin.rstrip("/") in _allowed_frontend_origins()
    ):
        return return_origin.rstrip("/")
    return settings.frontend_base_url.rstrip("/")
