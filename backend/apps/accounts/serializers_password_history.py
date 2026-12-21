"""Rows of Organization > Admin Changed Employee Passwords. There is no password field to serialize: nothing here holds one."""
from rest_framework import serializers

from apps.accounts.models import EmployeePasswordChange, User


class EmployeePasswordRowSerializer(serializers.ModelSerializer):
    """One employee with their latest administrator password change (services_password_history: with_current_department and
    with_latest_change)."""

    employee = serializers.UUIDField(source='pk')
    employee_code = serializers.CharField(source='employee_id')
    employee_name = serializers.CharField(source='full_name')
    branch = serializers.SerializerMethodField()
    department = serializers.CharField(source='current_department')
    change_id = serializers.UUIDField(source='last_change_id')
    changed_at = serializers.DateTimeField(source='last_changed_at')
    changed_by_name = serializers.CharField(source='last_changed_by')
    is_assigned_password_current = serializers.SerializerMethodField()
    can_change_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            'employee', 'employee_code', 'employee_name', 'branch', 'department', 'employee_type', 'is_active', 'change_id',
            'changed_at', 'changed_by_name', 'is_assigned_password_current', 'can_change_password',
        )
        read_only_fields = fields

    def get_branch(self, employee):
        # The linked company code's current name; employee.branch is an older text copy that can be stale.
        return employee.branch_fk.branch_name if employee.branch_fk else employee.branch

    def get_is_assigned_password_current(self, employee):
        """Whether the password set by that latest change still signs the employee in."""
        return employee.is_active and not employee.changed_by_employee_since

    def get_can_change_password(self, employee):
        """Whether to offer Change Password on this row. Change Password re-checks everything when it is used, including a
        target who holds access the administrator lacks."""
        actor = self.context['request'].user
        return employee.is_active and employee.pk != actor.pk and (actor.is_superuser or not employee.is_superuser)


class PasswordHistoryRowSerializer(serializers.ModelSerializer):
    """One change in an employee's history. Context: latest_id, the id of their most recent change."""

    is_latest = serializers.SerializerMethodField()

    class Meta:
        model = EmployeePasswordChange
        fields = ('id', 'changed_by_name', 'changed_at', 'is_latest')
        read_only_fields = fields

    def get_is_latest(self, change):
        return change.pk == self.context['latest_id']
