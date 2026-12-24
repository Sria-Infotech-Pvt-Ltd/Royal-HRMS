"""Who may use the "requirements before marking attendance" tool: three permissions, with the settings permissions as a fallback so
existing administrators keep working. Reading needs `attendance_requirement.view` (or settings.view); changing the requirements
needs `.manage` (or settings.edit); waiving people needs `.waive` (or settings.edit)."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from core.permissions import has_perm


class _RequirementPermission(BasePermission):
    change_code = ''
    message = 'You do not have permission to use this.'

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return bool(has_perm(user, 'attendance_requirement.view') or has_perm(user, 'settings.view'))
        return bool(has_perm(user, self.change_code) or has_perm(user, 'settings.edit'))


class CanManageRequirements(_RequirementPermission):
    """Read with .view; change with .manage."""
    change_code = 'attendance_requirement.manage'


class CanWaiveRequirements(_RequirementPermission):
    """Read with .view; waive and revoke with .waive."""
    change_code = 'attendance_requirement.waive'
