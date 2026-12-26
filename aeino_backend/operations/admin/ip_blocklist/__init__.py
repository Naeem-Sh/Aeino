"""IP blocklist — security module for blocking malicious IPs.

Middleware checks Redis cache (TTL=5 min) before DB to keep hot-path latency low.
Admin endpoints are super_admin-only (no granular RBAC needed for a security primitive).
"""
