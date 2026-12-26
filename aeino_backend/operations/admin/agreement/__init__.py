"""Admin agreement-document management (ADR 0026, AG-2).

Upload / list / preview / publish / archive / delete-draft / download-original
for the versioned hosting agreement. The model, read-CRUD and pure transforms
live in ``operations/legal/`` (AG-1); this module is the admin-facing router +
orchestration service on top of them.
"""
