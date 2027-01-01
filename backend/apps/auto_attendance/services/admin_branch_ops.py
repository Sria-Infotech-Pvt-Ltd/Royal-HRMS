"""Branch-level views for HR: which branches can be switched on, who works in them, and a bulk on/off for chosen employees.

The per-employee list in admin_ops only shows people who already have a Smart Geo record, so a branch nobody is enabled in yet would
look empty. Here the list starts from the branch's own employees (the real branch foreign key, never the old name text) and shows each
person's Smart Geo and phone state next to them. Every change goes through admin_ops.set_employee, so scope, geofence checks and the
per-employee audit entry are exactly the same as switching one person on.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from core.employee_order import employee_id_order
from apps.accounts.services_time_exclusion import time_tracked_q
from apps.auto_attendance.models import AutoDeviceRegistry, EmployeeAutoEligibility
from core.person_photos import photo_urls_for
from apps.auto_attendance.services import admin_ops, audit, device_lifecycle, enrollment_email, enrollment_summary, geofence, phone_code_requests
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import scope_branch_id
from apps.branch.models import Branch

MAX_BULK_EMPLOYEES = 200
MAX_CODE_EMAILS = 50  # each code is one email sent while HR waits, so a request is kept short
CODE_EMAILED, CODE_EMAIL_FAILED, CODE_NO_EMAIL, CODE_FAILED = 'emailed', 'email_failed', 'no_email', 'failed'
CODE_HAS_PHONE, CODE_PENDING = 'has_phone', 'code_pending'
_EMAIL_TO_CODE_STATUS = {
    enrollment_email.STATUS_SENT: CODE_EMAILED, enrollment_email.STATUS_FAILED: CODE_EMAIL_FAILED, enrollment_email.STATUS_NO_EMAIL: CODE_NO_EMAIL,
}


def visible_branches(admin):
    queryset = Branch.objects.order_by('branch_name')
    allowed = scope_branch_id(admin)
    return queryset if allowed is None else queryset.filter(pk=allowed)


def branch_in_scope(admin, branch_id) -> Branch:
    """The branch, or the same 404 for a missing branch and one outside the admin's scope."""
    branch = visible_branches(admin).filter(pk=branch_id).first()
    if branch is None:
        raise AutoApiError('NOT_FOUND', 'Branch not found.', 404)
    return branch


def branch_rows(admin) -> list[dict]:
    """Every branch the admin may manage, with whether it can be switched on and how many people are in and enabled."""
    user_model = get_user_model()
    branches = list(visible_branches(admin))
    people = dict(
        user_model.objects.filter(time_tracked_q(), is_active=True, login_disabled=False, branch_fk__in=branches)
        .values('branch_fk').annotate(total=Count('pk')).values_list('branch_fk', 'total'),
    )
    enabled = dict(
        EmployeeAutoEligibility.objects.filter(
            effective_to__isnull=True, is_enabled=True, monitoring_branch__in=branches, employee__is_active=True, employee__login_disabled=False,
        )
        .values('monitoring_branch').annotate(total=Count('pk')).values_list('monitoring_branch', 'total'),
    )
    return [{
        'branchId': branch.pk, 'name': branch.branch_name, 'isActive': branch.status == 'active', 'hasGeofence': geofence.is_configured(branch),
        'employeeCount': people.get(branch.pk, 0), 'enabledCount': enabled.get(branch.pk, 0),
    } for branch in branches]


STATUS_FILTERS = ('on', 'off', 'registered', 'needs_phone', 'code_waiting', 'email_problem')


def employee_queryset(branch, search: str = '', status: str = ''):
    """The branch's active employees, optionally narrowed by a name or employee-code search and a roll-out status."""
    return _scoped_employees(get_user_model().objects.filter(time_tracked_q(), is_active=True, login_disabled=False, branch_fk=branch), search, status)


def all_employee_queryset(admin, search: str = '', status: str = ''):
    """Active employees of every branch this admin may manage (the all-branches view of the screen)."""
    people = get_user_model().objects.filter(time_tracked_q(), is_active=True, login_disabled=False, branch_fk__in=list(visible_branches(admin)))
    return _scoped_employees(people, search, status)


def _scoped_employees(queryset, search: str, status: str):
    queryset = queryset.select_related('branch_fk').order_by(*employee_id_order(), 'pk')
    search = search.strip()[:100]
    if search:
        queryset = queryset.filter(Q(full_name__icontains=search) | Q(employee_id__icontains=search))
    return queryset.filter(pk__in=_ids_with_status(queryset, status)) if status in STATUS_FILTERS else queryset


def _ids_with_status(queryset, status: str) -> list:
    """The people in `queryset` who match one roll-out filter: switched on or off, phone registered, still needing a phone, and so on."""
    people = list(queryset.select_related(None).only('pk', 'email'))
    ids = [person.pk for person in people]
    on = set(EmployeeAutoEligibility.objects.filter(employee_id__in=ids, effective_to__isnull=True, is_enabled=True).values_list('employee_id', flat=True))
    if status == 'on':
        return list(on)
    if status == 'off':
        return [pk for pk in ids if pk not in on]
    registries = {registry.employee_id: registry for registry in AutoDeviceRegistry.objects.filter(employee_id__in=on)}
    active = {AutoDeviceRegistry.STATE_ACTIVE, AutoDeviceRegistry.STATE_SUSPENDED}
    registered = [pk for pk in on if registries.get(pk) and registries[pk].state in active]
    if status == 'registered':
        return registered
    needs = [person for person in people if person.pk in on and person.pk not in set(registered)]
    if status == 'needs_phone':
        return [person.pk for person in needs]
    if status == 'code_waiting':
        return [person.pk for person in needs if enrollment_summary.is_code_waiting(registries.get(person.pk))]
    last = enrollment_summary.latest_code_emails([person.pk for person in needs])   # email_problem: the last email failed, or there is no address
    return [person.pk for person in needs if not (person.email or '').strip() or (last.get(str(person.pk)) or {}).get('status') == enrollment_email.STATUS_FAILED]


def _email_info(last, employee) -> dict:
    """Where this person's phone-code email stands: sent, failed, no address on file, or never emailed."""
    if not (employee.email or '').strip():
        return {'status': 'no_email', 'at': None}
    if last is None:
        return {'status': 'not_emailed', 'at': None}
    return {'status': last['status'], 'at': last['at']}


def employee_rows(employees, request=None) -> list[dict]:
    """One row per employee on the page. Two lookups for the whole page, not two per person."""
    ids = [employee.pk for employee in employees]
    rows = {row.employee_id: row for row in EmployeeAutoEligibility.objects.filter(employee_id__in=ids, effective_to__isnull=True)}
    registries = {registry.employee_id: registry for registry in AutoDeviceRegistry.objects.filter(employee_id__in=ids)}
    asked = phone_code_requests.open_requests(ids)
    last_email = enrollment_summary.latest_code_emails(ids)
    photos = photo_urls_for(ids, request)
    result = []
    for employee in employees:
        eligibility, registry = rows.get(employee.pk), registries.get(employee.pk)
        result.append({
            'employeeId': str(employee.pk), 'employeeCode': employee.employee_id, 'name': employee.full_name,
            'branchId': employee.branch_fk_id, 'branchName': employee.branch_fk.branch_name if employee.branch_fk_id else '',
            'isEnabled': bool(eligibility and eligibility.is_enabled), 'mode': eligibility.mode if eligibility else None,
            'monitoringBranchId': eligibility.monitoring_branch_id if eligibility else None,
            'deviceState': registry.state if registry else 'none',
            'codeRequestedAt': (asked.get(str(employee.pk)) or {}).get('at'),
            'codeRequestReason': (asked.get(str(employee.pk)) or {}).get('reason'),
            'codePending': enrollment_summary.is_code_waiting(registry),
            'codeEmail': _email_info(last_email.get(str(employee.pk)), employee),
            'profilePhotoUrl': photos.get(employee.pk),
        })
    return result


def _issue_code(admin, employee, reason: str, ip_address) -> str:
    """Give one newly switched-on employee a phone code by email. Never returns the code: a bulk answer must not carry many secrets.

    Only people with no phone (or a removed one) get a code. Someone who already has a phone, or a code still waiting to be used, is
    left alone, so pressing the button twice cannot cancel codes that were just sent. A failed email loses nothing: HR gives a code from the row."""
    # The check and the new code happen under one row lock, so two requests for the same person (a double click, a retry after a
    # timeout) cannot both pass the check: the second waits, then sees the waiting code and leaves it alone.
    try:
        with transaction.atomic():
            registry = device_lifecycle.get_registry(employee, lock=True)
            if registry.state not in (AutoDeviceRegistry.STATE_NONE, AutoDeviceRegistry.STATE_REVOKED):
                return CODE_HAS_PHONE
            if registry.enrollment_code_hash and registry.enrollment_expires_at and registry.enrollment_expires_at > timezone.now():
                return CODE_PENDING
            opened = device_lifecycle.open_enrollment(employee, admin, window_hours=None, reason=reason, ip_address=ip_address)
    except AutoApiError:
        return CODE_FAILED
    status = enrollment_email.send_enrollment_code_email(employee, admin, opened['enrollmentCode'], opened['enrollmentExpiresAt'])
    audit.record(admin, 'auto_attendance_enrollment_emailed', object_id=employee.pk, changes={'email_status': status, 'bulk': True}, ip_address=ip_address)
    return _EMAIL_TO_CODE_STATUS[status]


def _bulk_one(admin, employee, branch, is_enabled: bool, reason: str, ip_address, send_codes: bool = False) -> dict:
    before = current_row(employee.pk)
    # Switching off keeps the branch the employee is monitored at; switching on uses the branch chosen on screen.
    target = before.monitoring_branch if (not is_enabled and before is not None) else branch
    try:
        row = admin_ops.set_employee(admin, employee, is_enabled=is_enabled, branch=target, reason=reason, ip_address=ip_address)
    except AutoApiError as exc:
        return {'employeeId': str(employee.pk), 'outcome': 'failed', 'code': exc.code}
    changed = before is None or before.pk != row.pk
    item = {'employeeId': str(employee.pk), 'outcome': 'updated' if changed else 'unchanged', 'code': ''}
    if send_codes and is_enabled:
        item['codeStatus'] = _issue_code(admin, employee, reason, ip_address)
    return item


def bulk_set(admin, branch: Branch, employee_ids: list, is_enabled: bool, reason: str, ip_address=None, send_codes: bool = False) -> dict:
    """Switch the chosen employees of one branch on or off. One failure never stops the others; each person gets their own outcome."""
    if not employee_ids or len(employee_ids) > MAX_BULK_EMPLOYEES:
        raise AutoApiError('INVALID_REQUEST', f'Choose between 1 and {MAX_BULK_EMPLOYEES} employees.', 400)
    unique_ids = list(dict.fromkeys(employee_ids))
    if send_codes and not is_enabled:
        raise AutoApiError('INVALID_REQUEST', 'Phone codes can only be sent when switching people on.', 400)
    if send_codes and len(unique_ids) > MAX_CODE_EMAILS:
        raise AutoApiError('INVALID_REQUEST', f'Choose at most {MAX_CODE_EMAILS} people to email codes to at once.', 400)
    found = {str(user.pk): user for user in get_user_model().objects.filter(pk__in=unique_ids, is_active=True, login_disabled=False, branch_fk=branch)}
    results = []
    for employee_id in unique_ids:
        employee = found.get(str(employee_id))
        if employee is None:
            results.append({'employeeId': str(employee_id), 'outcome': 'failed', 'code': 'NOT_IN_BRANCH'})  # unknown, inactive or another branch: one answer
            continue
        results.append(_bulk_one(admin, employee, branch, is_enabled, reason, ip_address, send_codes))
    summary = {name: sum(1 for item in results if item['outcome'] == name) for name in ('updated', 'unchanged', 'failed')}
    if send_codes:
        summary['codesEmailed'] = sum(1 for item in results if item.get('codeStatus') == CODE_EMAILED)
        summary['codesSkipped'] = sum(1 for item in results if item.get('codeStatus') in (CODE_HAS_PHONE, CODE_PENDING))
        summary['codesNeedYou'] = sum(1 for item in results if item.get('codeStatus') in (CODE_EMAIL_FAILED, CODE_NO_EMAIL, CODE_FAILED))
    audit.record(admin, 'auto_attendance_eligibility_bulk', object_id=branch.pk,
                 changes={'enabled': is_enabled, 'branch_id': branch.pk, 'requested': len(unique_ids), 'reason': reason, **summary}, ip_address=ip_address)
    return {'branchId': branch.pk, 'isEnabled': is_enabled, **summary, 'results': results}
