"""Audit log — every request that hits the API is logged.

The middleware (operations.admin.audit.middleware.ActivityLogMiddleware)
captures every request, sanitizes the body, and writes a row asynchronously.

The router exposes a read-only viewer for staff.
"""
