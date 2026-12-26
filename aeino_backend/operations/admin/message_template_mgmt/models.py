"""Re-export the existing MessageTemplate model from the notification module
so the admin module talks to a single source of truth.

Lazy ``__getattr__`` avoids a circular import when ``models/__init__.py``
eagerly imports this module while ``operations.notification.models`` is
still initialising.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from operations.notification.models import MessageTemplate

__all__ = ["MessageTemplate"]


def __getattr__(name: str) -> object:
    if name == "MessageTemplate":
        from operations.notification.models import MessageTemplate as _MT

        return _MT
    raise AttributeError(name)
