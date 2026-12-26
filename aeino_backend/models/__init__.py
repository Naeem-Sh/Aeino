"""SQLAlchemy models — re-exported for Alembic discovery.

Add new model imports here as each module's models land.
"""

import operations.admin.accounting.models
import operations.admin.audit.models
import operations.admin.auth.models
import operations.admin.formula.models
import operations.admin.rbac.models
import operations.admin.system_setting.models

# Import every model module so SQLAlchemy registers them on Base.metadata.
import operations.auth.models
import operations.bank_card.models
import operations.ceremony.models
import operations.gift.models
import operations.notification.models
import operations.payment.models  # noqa: F401
from models.base import Base

# admin/message_template_mgmt/models.py is a lazy re-export of the
# notification module's MessageTemplate — no import needed here, the
# table is registered via notification.models above.

__all__ = ["Base"]
