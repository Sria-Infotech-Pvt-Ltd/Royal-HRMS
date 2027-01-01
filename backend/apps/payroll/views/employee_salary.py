from core.employee_order import employee_id_order
from core.access import can_manage_team, in_charge_reports
import logging
import uuid as _uuid_mod
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success
from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeeSalaryConfig
from apps.payroll.serializers import EmployeeSalaryConfigSerializer
from apps.payroll.services_ctc_preview import PreviewRefused, preview_ctc
from apps.payroll.services_salary_impact import SalaryChangeRefused, apply_salary_change, preview_salary_change
from apps.payroll.services_salary_removal import delete_past_salary, is_deletable, leaves_no_salary
from apps.payroll.services_salary_revision_rules import correction_error
from apps.payroll.services_salary_timeline import end_dates, timelines
from apps.payroll.services_salary_setup_eligibility import is_salary_setup_eligible, not_eligible_message
from apps.payroll.views.shared import _is_admin

User = get_user_model()


def _resolve_employee(identifier):
    """Accept a UUID string or an employee_id display code; return the User or None. An ID the person held until they were confirmed
    still finds them: a record that was open at that moment keeps asking with it."""
    from apps.accounts.services_employee_id_history import current_id_for

    try:
        _uuid_mod.UUID(str(identifier))
        return User.objects.filter(pk=identifier, is_active=True).first()
    except (ValueError, AttributeError):
        return User.objects.filter(employee_id=current_id_for(str(identifier)), is_active=True).first()

logger = logging.getLogger(__name__)


def _is_true(value) -> bool:
    return value is True or str(value).strip().lower() == 'true'


def _id_list(value) -> list[str] | None:
    if value is None:
        return []
    if not isinstance(value, list):
        return None
    return [str(item) for item in value]


def _change_options(data) -> tuple[dict, str | None]:
    """The optional part of a salary save: historical correction, periods to recompute, periods to pay as arrears."""
    recompute, arrears = _id_list(data.get('recompute_cycles')), _id_list(data.get('arrears_cycles'))
    if recompute is None or arrears is None:
        return {}, 'recompute_cycles and arrears_cycles must be lists of payroll ids.'
    options = {
        'historical': _is_true(data.get('historical_correction')), 'recompute_cycles': recompute, 'arrears_cycles': arrears,
    }
    try:
        if data.get('arrears_month'):
            options['arrears_month'] = date.fromisoformat(str(data['arrears_month']))
        if data.get('expected_arrears_total') not in (None, ''):
            options['expected_arrears_total'] = Decimal(str(data['expected_arrears_total']))
    except (ValueError, InvalidOperation):
        return {}, 'arrears_month must be a date and expected_arrears_total a number.'
    return options, None


def _past_salary_text(config) -> str | None:
    """For a salary that already ended: lists show the salary in force today, so say where the saved one went."""
    end = end_dates(timelines([config.employee_id]).get(config.employee_id, [])).get(config.pk)
    if end is None or end >= timezone.localdate():
        return None
    return (f'Past salary saved for {config.effective_from:%d %b %Y} to {end:%d %b %Y}. The current salary has not '
            'changed. The past one is under Salary history.')


def _saved_message(result) -> str:
    parts = [_past_salary_text(result.config) or 'Salary config assigned.']
    if result.recomputed:
        parts.append(f'Recomputed: {", ".join(result.recomputed)}.')
    if result.not_recomputed:
        parts.append(f'Could not recompute {", ".join(result.not_recomputed)}: recompute it from the Payroll screen.')
    if result.arrears_month:
        kind = 'arrears' if result.arrears_total >= 0 else 'recovery'
        parts.append(f'Salary {kind} added to {result.arrears_month:%B %Y} payroll.')
    if result.still_outdated:
        parts.append(f'Recompute {", ".join(result.still_outdated)} before releasing it.')
    return ' '.join(parts)


class EmployeeSalaryConfigListView(APIView):
    """List active salary configs (all employees) / assign CTC to an employee."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view salary configurations.', http_status=403)

        configs = EmployeeSalaryConfig.objects.filter(is_active=True).select_related(
            'employee', 'salary_structure',
        ).order_by(*employee_id_order('employee'))

        # Matches the scoping already applied to the /employees/ list
        # (EmployeeListCreateView.get()), which this list is zipped against on
        # the frontend — without matching it exactly, IDs never lined up and
        # every row read "Not set".
        #   - A manager (can_manage_team) only sees their own direct reports'
        #     configs, not their whole branch's.
        #   - Everyone else without settings.edit is branch-scoped.
        if not _is_admin(request.user):
            if can_manage_team(request.user):
                configs = configs.filter(in_charge_reports(request.user, 'employee__'))
            elif request.user.branch:
                configs = configs.filter(employee__branch=request.user.branch)
            else:
                return error(
                    'Your account is not assigned to a branch. Contact an administrator.',
                    http_status=400,
                )

        page_obj, paginator = paginate(configs, request, strict_pages=True)
        serializer = EmployeeSalaryConfigSerializer(page_obj.object_list, many=True)
        return success(
            'Employee salary configs retrieved.',
            paginated_data(paginator, page_obj, serializer.data),
        )

    def post(self, request):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can assign salary configs.', http_status=403)

        # Accept UUID or display code (e.g. RSS00017) for the employee field
        employee_identifier = request.data.get('employee', '')
        employee = _resolve_employee(employee_identifier)
        if not employee:
            return error('Employee not found or is inactive.')
        if not _is_admin(request.user) and employee.branch != request.user.branch:
            return error('Access denied.', http_status=403)

        options, problem = _change_options(request.data)
        if problem:
            return error(problem)
        try:
            result = apply_salary_change(
                employee, request.data, request.user, ip_address=get_client_ip(request), **options,
            )
        except SalaryChangeRefused as exc:
            return error(exc.message, data=exc.data or None, http_status=exc.http_status)
        if result.unchanged:
            return success(
                'No change — this salary is already set, so nothing was saved.',
                {**EmployeeSalaryConfigSerializer(result.config).data, 'unchanged': True},
            )
        message = _saved_message(result)
        return success(message, {
            **EmployeeSalaryConfigSerializer(result.config).data,
            'recomputed': result.recomputed, 'not_recomputed': result.not_recomputed,
            'still_outdated': result.still_outdated,
            'arrears_total': str(result.arrears_total),
            'arrears_month': result.arrears_month.isoformat() if result.arrears_month else None,
        }, http_status=201)


class SalaryImpactView(APIView):
    """What saving a salary would do: the history as it will be and the payroll periods it touches. Nothing is saved."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can assign salary configs.', http_status=403)
        employee = _resolve_employee(request.data.get('employee', ''))
        if not employee:
            return error('Employee not found or is inactive.')
        if not _is_admin(request.user) and employee.branch != request.user.branch:
            return error('Access denied.', http_status=403)
        try:
            preview = preview_salary_change(
                employee, request.data, request.user, historical=_is_true(request.data.get('historical_correction')),
            )
        except SalaryChangeRefused as exc:
            return error(exc.message, data=exc.data or None, http_status=exc.http_status)
        return success('Salary change reviewed.', preview)


class SalaryRecordBreakdownView(APIView):
    """One salary record's earnings, deductions and employer contributions, on the rules of the last month it was (or is)
    in force. Own record, or payroll.view within the caller's branch, as for the salary history."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        from apps.branch.models import Branch

        config = get_object_or_404(EmployeeSalaryConfig.objects.select_related('employee', 'salary_structure'), pk=pk)
        employee = config.employee
        if employee.pk != request.user.pk:
            if not _has_perm(request.user, 'payroll.view'):
                return error('Only HR admin can view salary history.', http_status=403)
            if not _is_admin(request.user) and employee.branch != request.user.branch:
                return error('Access denied.', http_status=403)
        last_day = end_dates(timelines([employee.pk]).get(employee.pk, [])).get(config.pk) or date.today()
        try:
            breakdown = preview_ctc(
                annual_ctc=config.annual_ctc, annual_variable_pay=config.annual_variable_pay,
                structure=config.salary_structure, employee=employee, overrides=config.earnings_override,
                branch=Branch.objects.select_related('state').filter(branch_name=employee.branch).first(),
                as_of=max(config.effective_from, min(last_day, date.today())),
            )
        except PreviewRefused as exc:
            return error(str(exc))
        return success('Salary breakdown calculated.', breakdown)


def _deleted_message(removed) -> str:
    until = f' to {removed.effective_to:%d %b %Y}' if removed.effective_to else ''
    parts = [f'Past salary deleted: {removed.effective_from:%d %b %Y}{until}.']
    if removed.brought_back:
        parts.append('The earlier correction for the same date is used again.')
    if removed.first_salary_from:
        parts.append(f'The first salary now starts on {removed.first_salary_from:%d %b %Y}.')
    if removed.arrears_months:
        parts.append(f'Its arrears were removed from {", ".join(removed.arrears_months)} payroll.')
    if removed.months_to_recompute:
        parts.append(f'Recompute {", ".join(removed.months_to_recompute)} before releasing it.')
    return ' '.join(parts)


class EmployeeSalaryConfigDetailView(APIView):
    """Retrieve / update a single salary config record, or delete a past one (services_salary_removal)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view salary configurations.', http_status=403)

        config = get_object_or_404(EmployeeSalaryConfig, pk=pk)
        if not _is_admin(request.user) and config.employee.branch != request.user.branch:
            return error('Access denied.', http_status=403)
        return success('Salary config retrieved.', EmployeeSalaryConfigSerializer(config).data)

    def put(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can update salary configs.', http_status=403)

        config = get_object_or_404(EmployeeSalaryConfig, pk=pk)
        if not _is_admin(request.user) and config.employee.branch != request.user.branch:
            return error('Access denied.', http_status=403)
        # An existing record of a non-permanent employee stays as it is (history), but is not changed through Salary Setup.
        if not is_salary_setup_eligible(config.employee):
            return error(not_eligible_message(config.employee))
        serializer = EmployeeSalaryConfigSerializer(config, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        serializer.validated_data.pop('employee', None)   # a record never moves to another employee
        with transaction.atomic():
            User.objects.select_for_update(of=('self',)).get(pk=config.employee_id)
            problem = correction_error(config, serializer.validated_data)
            if problem:
                field, reason = problem
                return error(reason, data={'errors': {field: [reason]}})
            tracked = ('annual_ctc', 'annual_variable_pay', 'effective_from', 'salary_structure_id', 'earnings_override')
            before = {name: str(getattr(config, name)) for name in tracked}
            serializer.save(modified_by=request.user)
            after = {name: str(getattr(config, name)) for name in tracked}
            AuditLog.objects.create(
                user=request.user, action='salary_record_edited', module='payroll', object_id=str(config.employee_id),
                changes={'salary_record': str(config.pk),
                         'before': {name: before[name] for name in tracked if before[name] != after[name]},
                         'after': {name: after[name] for name in tracked if before[name] != after[name]}},
                branch=config.employee.branch, ip_address=get_client_ip(request),
            )
        return success('Salary config updated.', serializer.data)

    def delete(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can delete a past salary.', http_status=403)
        config = get_object_or_404(EmployeeSalaryConfig, pk=pk)
        if not _is_admin(request.user) and config.employee.branch != request.user.branch:
            return error('Access denied.', http_status=403)
        try:
            removed = delete_past_salary(config.pk, request.user, ip_address=get_client_ip(request))
        except SalaryChangeRefused as exc:
            return error(exc.message, data=exc.data or None, http_status=exc.http_status)
        return success(_deleted_message(removed), {'months_to_recompute': removed.months_to_recompute})


class EmployeeSalaryHistoryView(APIView):
    """All salary config records for a specific employee (history)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, employee_pk):
        employee = _resolve_employee(employee_pk)
        # Everyone may read their OWN pay history (it is on their payslips and
        # in My Profile); anyone else's needs payroll.view.
        is_own_record = bool(employee) and employee.pk == request.user.pk
        if not is_own_record and not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view salary history.', http_status=403)

        if not employee:
            return error('Employee not found.', http_status=404)
        if not is_own_record and not _is_admin(request.user) and employee.branch != request.user.branch:
            return error('Access denied.', http_status=403)

        configs = list(EmployeeSalaryConfig.objects.filter(
            employee=employee,
        ).select_related('employee', 'salary_structure', 'created_by', 'modified_by').order_by('-effective_from', '-created_at'))
        ends = end_dates([config for config in reversed(configs) if not config.is_superseded])
        today = date.today()
        # Who recorded it is for payroll staff, not part of the employee's own pay history.
        shows_authors = _has_perm(request.user, 'payroll.view')
        may_delete = not is_own_record and _has_perm(request.user, 'payroll.edit')
        rows = []
        for config, row in zip(configs, EmployeeSalaryConfigSerializer(configs, many=True).data):
            last_day = ends.get(config.pk)
            if config.is_superseded:
                state = 'replaced'
            elif config.effective_from > today:
                state = 'scheduled'
            else:
                state = 'past' if last_day and last_day < today else 'current'
            rows.append({
                **row, 'effective_to': last_day.isoformat() if last_day else None, 'state': state,
                'created_by_name': config.created_by.full_name if shows_authors and config.created_by else None,
                'modified_by_name': config.modified_by.full_name if shows_authors and config.modified_by else None,
                'can_delete': may_delete and is_deletable(config, configs),
                'delete_leaves_no_salary': leaves_no_salary(config, configs),
            })
        return success('Salary history retrieved.', rows)
