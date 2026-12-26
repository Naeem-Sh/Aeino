"""Admin user CRUD — invites, listing, role/permission management.

Operates on the same `users` table as host accounts, distinguished by
`role in ('admin', 'super_admin', 'support')`.
"""
