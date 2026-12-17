"""Branch-level views for HR: which branches can be switched on, who works in them, and a bulk on/off for chosen employees.

The per-employee list in admin_ops only shows people who already have a Smart Geo record, so a branch nobody is enabled in yet would
look empty. Here the list starts from the branch's own employees (the real branch foreign key, never the old name text) and shows each
person's Smart Geo and phone state next to them. Every change goes through admin_ops.set_employee, so scope, geofence checks and the
per-employee audit entry are exactly the same as switching one person on.
"""
from django.contrib.auth import get_user_model
from django.db.models import Count, Q

from apps.auto_attendance.models import AutoDeviceRegistry, EmployeeAutoEligibility
from apps.auto_attendance.services import admin_ops, audit, geofence
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import scope_branch_id
from apps.branch.models import Branch

MAX_BULK_EMPLOYEES = 200


def _visible_branches(admin):
    queryset = Branch.objects.order_by('branch_name')
    allowed = scope_branch_id(admin)
    return queryset if allowed is None else queryset.filter(pk=allowed)


def branch_in_scope(admin, branch_id) -> Branch:
    """The branch, or the same 404 for a missing branch and one outside the admin's scope."""
    branch = _visible_branches(admin).filter(pk=branch_id).first()
    if branch is None:
        raise AutoApiError('NOT_FOUND', 'Branch not found.', 404)
    return branch


def branch_rows(admin) -> list[dict]:
    """Every branch the admin may manage, with whether it can be switched on and how many people are in and enabled."""
    user_model = get_user_model()
    branches = list(_visible_branches(admin))
    people = dict(
        user_model.objects.filter(is_active=True, branch_fk__in=branches).values('branch_fk').annotate(total=Count('pk')).values_list('branch_fk', 'total'),
    )
    enabled = dict(
        EmployeeAutoEligibility.objects.filter(effective_to__isnull=True, is_enabled=True, monitoring_branch__in=branches, employee__is_active=True)
        .values('monitoring_branch').annotate(total=Count('pk')).values_list('monitoring_branch', 'total'),
    )
    return [{
        'branchId': branch.pk, 'name': branch.branch_name, 'isActive': branch.status == 'active', 'hasGeofence': geofence.is_configured(branch),
        'employeeCount': people.get(branch.pk, 0), 'enabledCount': enabled.get(branch.pk, 0),
    } for branch in branches]


def employee_queryset(branch, search: str = ''):
    """The branch's active employees, optionally narrowed by a name or employee-code search."""
    queryset = get_user_model().objects.filter(is_active=True, branch_fk=branch).order_by('full_name', 'pk')
    search = search.strip()[:100]
    if search:
        queryset = queryset.filter(Q(full_name__icontains=search) | Q(employee_id__icontains=search))
    return queryset


def employee_rows(employees) -> list[dict]:
    """One row per employee on the page. Two lookups for the whole page, not two per person."""
    ids = [employee.pk for employee in employees]
    rows = {row.employee_id: row for row in EmployeeAutoEligibility.objects.filter(employee_id__in=ids, effective_to__isnull=True)}
    registries = {registry.employee_id: registry for registry in AutoDeviceRegistry.objects.filter(employee_id__in=ids)}
    result = []
    for employee in employees:
        eligibility, registry = rows.get(employee.pk), registries.get(employee.pk)
        result.append({
            'employeeId': str(employee.pk), 'employeeCode': employee.employee_id, 'name': employee.full_name,
            'isEnabled': bool(eligibility and eligibility.is_enabled), 'mode': eligibility.mode if eligibility else None,
            'monitoringBranchId': eligibility.monitoring_branch_id if eligibility else None,
            'deviceState': registry.state if registry else 'none',
        })
    return result


def _bulk_one(admin, employee, branch, is_enabled: bool, reason: str, ip_address) -> dict:
    before = current_row(employee.pk)
    # Switching off keeps the branch the employee is monitored at; switching on uses the branch chosen on screen.
    target = before.monitoring_branch if (not is_enabled and before is not None) else branch
    try:
        row = admin_ops.set_employee(admin, employee, is_enabled=is_enabled, branch=target, reason=reason, ip_address=ip_address)
    except AutoApiError as exc:
        return {'employeeId': str(employee.pk), 'outcome': 'failed', 'code': exc.code}
    changed = before is None or before.pk != row.pk
    return {'employeeId': str(employee.pk), 'outcome': 'updated' if changed else 'unchanged', 'code': ''}


def bulk_set(admin, branch: Branch, employee_ids: list, is_enabled: bool, reason: str, ip_address=None) -> dict:
    """Switch the chosen employees of one branch on or off. One failure never stops the others; each person gets their own outcome."""
    if not employee_ids or len(employee_ids) > MAX_BULK_EMPLOYEES:
        raise AutoApiError('INVALID_REQUEST', f'Choose between 1 and {MAX_BULK_EMPLOYEES} employees.', 400)
    unique_ids = list(dict.fromkeys(employee_ids))
    found = {str(user.pk): user for user in get_user_model().objects.filter(pk__in=unique_ids, is_active=True, branch_fk=branch)}
    results = []
    for employee_id in unique_ids:
        employee = found.get(str(employee_id))
        if employee is None:
            results.append({'employeeId': str(employee_id), 'outcome': 'failed', 'code': 'NOT_IN_BRANCH'})  # unknown, inactive or another branch: one answer
            continue
        results.append(_bulk_one(admin, employee, branch, is_enabled, reason, ip_address))
    summary = {name: sum(1 for item in results if item['outcome'] == name) for name in ('updated', 'unchanged', 'failed')}
    audit.record(admin, 'auto_attendance_eligibility_bulk', object_id=branch.pk,
                 changes={'enabled': is_enabled, 'branch_id': branch.pk, 'requested': len(unique_ids), 'reason': reason, **summary}, ip_address=ip_address)
    return {'branchId': branch.pk, 'isEnabled': is_enabled, **summary, 'results': results}
