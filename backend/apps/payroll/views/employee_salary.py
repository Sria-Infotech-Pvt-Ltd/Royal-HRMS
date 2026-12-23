from core.employee_order import employee_id_order
from core.access import can_manage_team
import logging
import uuid as _uuid_mod

from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from core.responses import error, first_error, success
from apps.payroll.models import EmployeeSalaryConfig
from apps.payroll.serializers import EmployeeSalaryConfigSerializer
from apps.payroll.services_salary_assignment import save_salary_revision
from apps.payroll.services_salary_revision_rules import revision_date_error
from apps.payroll.services_salary_setup_eligibility import is_salary_setup_eligible, not_eligible_message
from apps.payroll.views.shared import _is_admin

User = get_user_model()


def _resolve_employee(identifier):
    """Accept a UUID string or an employee_id display code; return the User or None."""
    try:
        _uuid_mod.UUID(str(identifier))
        return User.objects.filter(pk=identifier, is_active=True).first()
    except (ValueError, AttributeError):
        return User.objects.filter(employee_id=identifier, is_active=True).first()

logger = logging.getLogger(__name__)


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
                configs = configs.filter(employee__reporting_manager=request.user)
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

        # Validation, the unchanged-salary and date rules, and the save are shared with approved appraisal increments.
        result = save_salary_revision(employee, request.data, request.user)
        if result.error:
            return error(result.error, data=result.error_data) if result.error_data else error(result.error)
        if result.unchanged:
            return success(
                'No change — this salary is already set, so nothing was saved.',
                {**EmployeeSalaryConfigSerializer(result.config).data, 'unchanged': True},
            )
        return success('Salary config assigned.', EmployeeSalaryConfigSerializer(result.config).data, http_status=201)


class EmployeeSalaryConfigDetailView(APIView):
    """Retrieve / update a single salary config record."""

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
        new_date = serializer.validated_data.get('effective_from')
        if new_date and new_date != config.effective_from:
            date_problem = revision_date_error(config.employee, min(new_date, config.effective_from))
            if date_problem:
                return error(date_problem, data={'errors': {'effective_from': [date_problem]}})

        serializer.save()
        return success('Salary config updated.', serializer.data)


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

        configs = EmployeeSalaryConfig.objects.filter(
            employee=employee,
        ).select_related('salary_structure').order_by('-effective_from')

        serializer = EmployeeSalaryConfigSerializer(configs, many=True)
        return success('Salary history retrieved.', serializer.data)
