"""Root dependency re-exports — all routers import from here.

Real implementations live in:
  - database.get_db_session
  - operations.auth.dependencies.get_current_user / require_csrf
  - operations.admin.auth.dependencies:
    get_admin_user / require_admin_csrf / require_admin_permission
"""

from database import get_db_session as _get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user as _get_admin_user,
)
from operations.admin.auth.dependencies import (
    require_admin_csrf as _require_admin_csrf,
)
from operations.admin.auth.dependencies import (
    require_admin_permission as _require_admin_permission,
)
from operations.admin.auth.dependencies import (
    require_super_admin as _require_super_admin,
)
from operations.auth.dependencies import get_current_user as _get_current_user
from operations.auth.dependencies import require_csrf as _require_csrf

# Re-exports
get_db_session = _get_db_session
get_current_user = _get_current_user
require_csrf = _require_csrf
get_admin_user = _get_admin_user
require_admin_csrf = _require_admin_csrf
require_admin_permission = _require_admin_permission
require_super_admin = _require_super_admin


# Backward-compat alias (some old callers may still import these)
require_admin = _require_super_admin
require_permission = _require_admin_permission
