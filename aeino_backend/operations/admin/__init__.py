"""Aeino admin module — staff console, RBAC, audit, formula, accounting.

All routers under /api/admin/* live here. Each sub-module follows the
standard router/service/crud/schema/models pattern.

Sub-modules:
  auth                  — admin login (email + password + TOTP), session, IP binding
  rbac                  — access_entity / access_group / permission / member
  users                 — admin user CRUD + invitations (super_admin only)
  audit                 — read-only audit log viewer
  formula               — formula templates + versions + preview
  accounting            — slim CoA + journal entries (double-entry)
  system_setting        — runtime config (commission, gateway, ...)
  message_template_mgmt — CRUD on SMS templates
  refund                — refund initiation + two-step approval
  settlement_mgmt       — manual settlement triggers
"""
