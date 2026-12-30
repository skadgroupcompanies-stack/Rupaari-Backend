"""Back-office roles. Each role is a Django auth Group with the same name (Owner, Manager, ...)."""

from typing import Optional

from rest_framework import permissions

ROLE_ORDER = ["owner", "manager", "catalogue", "operations", "support", "marketing", "finance"]

# Which roles may open each back-office area.
CATALOGUE_ROLES = {"owner", "manager", "catalogue"}
CONTENT_ROLES = {"owner", "manager", "catalogue", "marketing"}
ORDER_ROLES = {"owner", "manager", "operations", "support"}
FULFILMENT_ROLES = {"owner", "manager", "operations"}
CUSTOMER_ROLES = {"owner", "manager", "support"}
OFFER_ROLES = {"owner", "manager", "marketing"}
INBOX_ROLES = {"owner", "manager", "support", "marketing"}


def staff_role(user) -> Optional[str]:
    """The user's strongest back-office role id, or None for customers."""
    if not user or not getattr(user, "is_authenticated", False) or not user.is_staff:
        return None
    if user.is_superuser:
        return "owner"
    names = {g.name.lower() for g in user.groups.all()}
    for role in ROLE_ORDER:
        if role in names:
            return role
    return None


def roles_permission(*allowed_roles: str) -> type[permissions.BasePermission]:
    """Returns a DRF permission class allowing only the listed back-office roles."""
    allowed = set(allowed_roles)

    class _RolePermission(permissions.BasePermission):
        def has_permission(self, request, view):
            return staff_role(request.user) in allowed

    return _RolePermission
