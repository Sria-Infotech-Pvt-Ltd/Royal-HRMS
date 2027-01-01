"""Salary Setup: one endpoint that returns employees TOGETHER with their salary record (paginated, searchable), and a
summary for the KPI cards. Both read the same readiness definition (services_payroll_readiness) as the dashboards, so the
numbers on every screen agree.

GET  /api/payroll/salary-setup/           ?search= &status=all|configured|missing|ready|blocked|inactive &branch= &page= &page_size=
GET  /api/payroll/salary-setup/summary/   ?branch=  counts for the whole scope (or one branch of it), not the current page,
                                          plus the branch names in the scope for the branch filter
`branch` is a branch name as held on the employee record; it only narrows the caller's scope, never widens it.
POST /api/payroll/salary-setup/<employee uuid>/payroll-status/   {"is_active": bool}: include or leave out of payroll
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.employee_order import employee_id_order
from core.access import can_manage_team, in_charge_reports
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success
from apps.accounts.models import AuditLog
from apps.payroll.services_payroll_readiness import (
    PAYROLL_READY_REQUIREMENTS, payroll_employees, payroll_readiness,
)
from apps.payroll.services_payroll_status import set_payroll_active
from apps.payroll.services_salary_setup_eligibility import salary_setup_eligible
from apps.payroll.services_salary_timeline import record_in_force, timelines
from apps.payroll.views.shared import _is_admin

logger = logging.getLogger(__name__)

STATUS_FILTERS = ('all', 'configured', 'missing', 'ready', 'blocked', 'inactive')


def scoped_payroll_employees(user):
    """The employees `user` may see in Salary Setup, or (None, error response). Same scoping as the employee list: an
    admin sees everyone, a manager their direct reports, anyone else their own branch. Permanent employees only
    (services_salary_setup_eligibility), applied before search, counts and paging."""
    employees = salary_setup_eligible(payroll_employees())
    if _is_admin(user):
        return employees, None
    if can_manage_team(user):
        return employees.filter(in_charge_reports(user)), None
    if user.branch:
        return employees.filter(branch=user.branch), None
    return None, error('Your account is not assigned to a branch. Contact an administrator.', http_status=400)


def _in_branch(employees, request):
    """`employees` narrowed to the ?branch= name, or all of them when no branch is chosen. Applied after scoping, so a
    branch outside the caller's scope simply matches nobody."""
    branch = request.query_params.get('branch', '').strip()
    return employees.filter(branch=branch) if branch else employees


def _scope_branches(employees) -> list[str]:
    """The branch names the branch filter offers: those of the employees in scope, so nobody sees a branch they cannot open."""
    names = employees.order_by().values_list('branch', flat=True).distinct()
    return sorted(name for name in names if name)


def _salary_payload(config) -> dict | None:
    if config is None:
        return None
    return {
        'id': str(config.pk),
        'annual_ctc': str(config.annual_ctc),
        'annual_variable_pay': str(config.annual_variable_pay),
        'monthly_ctc': str(round(config.annual_ctc / 12, 2)),
        'effective_from': config.effective_from.isoformat(),
        'salary_structure': str(config.salary_structure_id) if config.salary_structure_id else None,
        'structure_name': config.salary_structure.name if config.salary_structure_id else None,
        'reason_note': config.reason_note,
    }


class SalarySetupSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view salary configurations.', http_status=403)
        employees, failure = scoped_payroll_employees(request.user)
        if failure:
            return failure
        data = payroll_readiness(_in_branch(employees, request)).summary()
        data['requirements'] = list(PAYROLL_READY_REQUIREMENTS)
        data['branches'] = _scope_branches(employees)
        return success('Salary setup summary retrieved.', data)


class SalarySetupListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view salary configurations.', http_status=403)
        employees, failure = scoped_payroll_employees(request.user)
        if failure:
            return failure

        status_filter = request.query_params.get('status', 'all')
        if status_filter not in STATUS_FILTERS:
            return error(f'status must be one of: {", ".join(STATUS_FILTERS)}.', http_status=400)

        employees = _in_branch(employees, request)
        snapshot = payroll_readiness(employees)
        rows = employees
        if status_filter == 'configured':
            rows = rows.filter(pk__in=snapshot.configured_ids)
        elif status_filter == 'missing':
            rows = rows.filter(pk__in=snapshot.missing_ids)
        elif status_filter == 'ready':
            rows = rows.filter(pk__in=snapshot.ready_ids)
        elif status_filter == 'blocked':
            rows = rows.filter(pk__in=snapshot.active_ids - snapshot.ready_ids)
        elif status_filter == 'inactive':
            rows = rows.filter(pk__in=snapshot.inactive_ids)

        search = request.query_params.get('search', '').strip()
        if search:
            rows = rows.filter(
                Q(full_name__icontains=search) | Q(employee_id__icontains=search) | Q(email__icontains=search)
                | Q(department__icontains=search) | Q(branch__icontains=search)
            )

        page_obj, paginator = paginate(rows.order_by(*employee_id_order()), request, strict_pages=True)
        page_employees = list(page_obj.object_list)
        records_by_employee = timelines([employee.pk for employee in page_employees])
        today = timezone.localdate()
        current, upcoming = {}, {}
        for employee_pk, records in records_by_employee.items():
            # The salary in force today; for someone whose salary has not started, the first one to come.
            current[employee_pk] = record_in_force(records, today) or records[0]
            upcoming[employee_pk] = next(
                (record for record in records if record.effective_from > max(today, current[employee_pk].effective_from)),
                None,
            )

        results = [
            {
                'uuid': str(employee.pk),
                'employee_id': employee.employee_id,
                'full_name': employee.full_name,
                'department': employee.department,
                'branch': employee.branch,
                'salary': _salary_payload(current.get(employee.pk)),
                'upcoming_salary': _salary_payload(upcoming.get(employee.pk)),
                'salary_record_count': len(records_by_employee.get(employee.pk, [])),
                'state': (
                    'configured' if employee.pk in snapshot.current_ids
                    else 'scheduled' if employee.pk in snapshot.scheduled_ids else 'missing'
                ),
                'payroll_ready': employee.pk in snapshot.ready_ids,
                'payroll_active': employee.pk not in snapshot.inactive_ids,
                'blockers': snapshot.blockers_for(employee.pk),
            }
            for employee in page_employees
        ]
        return success('Salary setup retrieved.', paginated_data(paginator, page_obj, results))


class PayrollStatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


class SalarySetupPayrollStatusView(APIView):
    """Include an employee in payroll (active) or leave them out of every payroll run (inactive)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, employee_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can change who is included in payroll.', http_status=403)
        employees, failure = scoped_payroll_employees(request.user)
        if failure:
            return failure
        employee = employees.filter(pk=employee_pk).first()
        if employee is None:
            return error('Employee not found.', http_status=404)
        serializer = PayrollStatusSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        is_active = serializer.validated_data['is_active']
        with transaction.atomic():
            changed = set_payroll_active(employee, is_active, request.user)
            if changed:
                AuditLog.objects.create(
                    user=request.user, action='employee_payroll_status_changed', module='payroll',
                    object_id=str(employee.pk), branch=request.user.branch, ip_address=get_client_ip(request),
                    changes={'employee_id': employee.employee_id, 'before': {'payroll_active': not is_active},
                             'after': {'payroll_active': is_active}},
                )
        if changed:
            logger.info('Employee %s marked %s for payroll by %s', employee.employee_id,
                        'active' if is_active else 'inactive', request.user.email)
        message = (
            f'{employee.full_name} is included in payroll again.' if is_active
            else f'{employee.full_name} is now left out of payroll.'
        )
        return success(message, {'payroll_active': is_active, 'changed': changed})
