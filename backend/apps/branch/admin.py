from django.contrib import admin

from apps.branch.models import Branch, City, EmployeeBranchAccess, State


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display  = ('name', 'code', 'is_active')
    list_filter   = ('is_active',)
    search_fields = ('name', 'code')


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display  = ('name', 'state', 'is_active')
    list_filter   = ('is_active', 'state')
    search_fields = ('name',)
    autocomplete_fields = ('state',)


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    # employees_count is NOT the model's own `employees_count` column — that
    # field is never written to anywhere (grepped: no assignment, no save()
    # override, no signal) and is always 0. The real count is computed live,
    # matching BranchSerializer.get_employees_count (apps/branch/serializers.py)
    # exactly, so admin and API never disagree.
    list_display  = ('branch_code', 'branch_name', 'city', 'state', 'status', 'is_headquarter', 'is_metro', 'geofencing_enabled', 'employees_count')
    list_filter   = ('status', 'is_headquarter', 'is_metro', 'geofencing_enabled', 'state')
    search_fields = ('branch_code', 'branch_name')
    autocomplete_fields = ('state', 'city')
    readonly_fields = ('created_at', 'updated_at')

    @admin.display(description='Employees')
    def employees_count(self, obj):
        # branch_fk, not branch=obj.branch_name — see User.branch_fk's
        # docstring (apps/accounts/models.py) and BranchSerializer's
        # identical fix (apps/branch/serializers.py).
        return obj.employees.filter(is_active=True, login_disabled=False).count()


@admin.register(EmployeeBranchAccess)
class EmployeeBranchAccessAdmin(admin.ModelAdmin):
    list_display  = ('employee', 'branch', 'is_primary', 'created_at')
    list_filter   = ('is_primary', 'branch')
    search_fields = ('employee__email', 'employee__employee_id', 'branch__branch_name')
    readonly_fields = ('id', 'created_at', 'updated_at')
