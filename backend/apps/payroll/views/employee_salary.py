import logging
import uuid as _uuid_mod

from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success
from apps.payroll.audit import log_change
from apps.payroll.models import EmployeeSalaryConfig
from apps.payroll.serializers import EmployeeSalaryConfigSerializer
from apps.payroll.services_salary_components import (
    ELIGIBILITY_FIELDS, RevisionNotAllowed, correct_effective_date, parse_components, resolve_template_structure,
    revision_problem, save_revision, specs_for_revision, specs_from_structure, summary,
)
from apps.payroll.services_payroll_approval import salary_branch_names, salary_employee_in_scope
from apps.payroll.views.cycles import _is_admin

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
            'employee', 'salary_structure', 'template_structure',
        ).prefetch_related('components').order_by('employee__full_name')

        # Matches the scoping already applied to the /employees/ list
        # (EmployeeListCreateView.get()), which this list is zipped against on
        # the frontend — without matching it exactly, IDs never lined up and
        # every row read "Not set".
        #   - A manager (can_manage_team) only sees their own direct reports'
        #     configs, not their whole branch's.
        #   - Everyone else without settings.edit is branch-scoped.
        if not _is_admin(request.user):
            names = salary_branch_names(request.user)
            if request.user.role and request.user.role.can_manage_team:
                configs = configs.filter(employee__reporting_manager=request.user)
            elif names is None:
                pass                                 # Payroll Branch Access: all branches
            elif names:
                # Own branch plus any branches given in Payroll Branch Access.
                configs = configs.filter(employee__branch__in=names)
            else:
                return error(
                    'Your account is not assigned to a branch. Contact an administrator.',
                    http_status=400,
                )

        # ?scope=employees — the active employees whose salary this user may set
        # (Salary Setup, for branches given in Payroll Branch Access, which the
        # employee directory doesn't list for a branch-scoped user).
        if request.query_params.get('scope') == 'employees':
            people = User.objects.filter(is_active=True).exclude(role__name='system_admin')
            if not _is_admin(request.user):
                names = salary_branch_names(request.user)
                if request.user.role and request.user.role.can_manage_team:
                    people = people.filter(reporting_manager=request.user)
                elif names is not None:
                    people = people.filter(branch__in=names)
            people = people.order_by('full_name')[:2000]
            return success('Employees in payroll scope.', {'results': [
                {'id': p.employee_id or str(p.pk), 'uuid': str(p.pk), 'full_name': p.full_name or '',
                 'employee_id': p.employee_id or '', 'department': p.department or '', 'branch': p.branch or ''}
                for p in people]})

        page_obj, paginator = paginate(configs, request)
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
        if not _is_admin(request.user) and not salary_employee_in_scope(request.user, employee):
            return error('Access denied.', http_status=403)

        data = {k: request.data.get(k) for k in ('annual_ctc', 'salary_structure', 'effective_from',
                                                  *ELIGIBILITY_FIELDS)
                if k in request.data}
        data['employee'] = str(employee.id)

        serializer = EmployeeSalaryConfigSerializer(data=data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        vd = serializer.validated_data
        annual_ctc = vd['annual_ctc']
        if annual_ctc <= 0:
            return error('Annual CTC must be greater than zero.')
        override = vd.get('salary_structure')
        template = resolve_template_structure(employee, override)

        # Components: HR's edited list from Assign CTC, or (for callers that
        # don't send any) a copy of the template's current components, so
        # later edits to the shared structure never change this revision.
        if request.data.get('components') is not None:
            specs, errors = parse_components(request.data.get('components'))
            if errors:
                return error(errors[0], data={'errors': errors})
        elif template is not None:
            specs = specs_from_structure(template.components.filter(is_active=True).order_by('order'))
        else:
            specs = []

        problem = revision_problem(employee, vd['effective_from'])
        if problem:
            return error(problem, data={'errors': [problem]})

        if str(request.data.get('dry_run', '')).lower() in ('1', 'true', 'yes'):
            return success('Preview ready. Nothing has been saved.', self._preview(
                employee, annual_ctc, vd['effective_from'], template, specs,
            ))

        try:
            config = save_revision(
                employee=employee, annual_ctc=annual_ctc, effective_from=vd['effective_from'],
                salary_structure=override, template_structure=template, specs=specs,
                user=request.user, ip_address=get_client_ip(request), source='assign_ctc',
                eligibility={f: vd[f] for f in ELIGIBILITY_FIELDS if f in vd},
            )
        except RevisionNotAllowed as exc:          # changed between the check above and the save
            return error(str(exc), data={'errors': [str(exc)]})
        logger.info(
            'Salary config created for %s (CTC ₹%s, %d components) by %s',
            employee.full_name, config.annual_ctc, len(specs), request.user.email,
        )
        config = EmployeeSalaryConfig.objects.prefetch_related('components').get(pk=config.pk)
        return success('Salary config assigned.', EmployeeSalaryConfigSerializer(config).data, http_status=201)

    @staticmethod
    def _preview(employee, annual_ctc, effective_from, template, specs) -> dict:
        out = {
            'template_structure': {'id': str(template.pk), 'name': template.name} if template else None,
            **summary(specs, annual_ctc),
            'previous': None,
        }
        if template is None and not specs:
            out['warnings'].insert(0, 'No salary structure applies (no employee, branch or company default '
                                      'structure). Add components, or set a structure first.')
        current = (EmployeeSalaryConfig.objects.filter(employee=employee, is_active=True)
                   .select_related('salary_structure', 'template_structure').prefetch_related('components').first())
        if current is not None:
            prev_specs, prev_structure = specs_for_revision(current, employee)
            out['previous'] = {
                'id': str(current.pk), 'annual_ctc': str(current.annual_ctc),
                'effective_from': current.effective_from.isoformat(),
                'structure_name': prev_structure.name if prev_structure else None,
                'is_snapshot': bool(current.components.all()),
                **summary(prev_specs or [], current.annual_ctc),
            }
            if effective_from == current.effective_from:
                out['warnings'].append('Same effective date as the current revision: this revision replaces it.')
        return out


class EmployeeSalaryConfigDetailView(APIView):
    """Retrieve / update a single salary config record."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view salary configurations.', http_status=403)

        config = get_object_or_404(EmployeeSalaryConfig, pk=pk)
        if not _is_admin(request.user) and not salary_employee_in_scope(request.user, config.employee):
            return error('Access denied.', http_status=403)
        return success('Salary config retrieved.', EmployeeSalaryConfigSerializer(config).data)

    def put(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can update salary configs.', http_status=403)

        config = get_object_or_404(EmployeeSalaryConfig, pk=pk)
        if not _is_admin(request.user) and not salary_employee_in_scope(request.user, config.employee):
            return error('Access denied.', http_status=403)
        # A revision with its own components is history: its salary terms are
        # changed by saving a new revision (Assign CTC), not edited in place.
        locked_fields = {'annual_ctc', 'effective_from', 'salary_structure', 'components'}
        if 'components' in request.data or (
            config.components.exists() and locked_fields & set(request.data.keys())
        ):
            return error('Salary terms of a saved revision cannot be edited. Assign a new CTC revision instead.')
        # Statutory eligibility applies from the next payroll processed with
        # this revision, so only the current revision's flags may change.
        if set(ELIGIBILITY_FIELDS) & set(request.data.keys()) and not config.is_active:
            return error('Statutory eligibility can only be changed on the current salary revision.')
        before = {f: getattr(config, f) for f in ELIGIBILITY_FIELDS}
        serializer = EmployeeSalaryConfigSerializer(config, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        serializer.save()
        log_change(request, 'payroll_eligibility_updated', config.pk, before,
                   {f: getattr(config, f) for f in ELIGIBILITY_FIELDS},
                   extra={'employee_id': config.employee.employee_id})
        return success('Salary config updated.', serializer.data)

    def patch(self, request, pk):
        """Correct a wrongly chosen effective date: {effective_from, reason}. Only a
        revision never used in payroll, within its neighbouring revisions, outside
        finalised payroll and not before the date of joining (see
        services_salary_components.effective_date_correction_problem)."""
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can correct salary configs.', http_status=403)
        config = get_object_or_404(EmployeeSalaryConfig.objects.select_related('employee'), pk=pk)
        if not _is_admin(request.user) and not salary_employee_in_scope(request.user, config.employee):
            return error('Access denied.', http_status=403)
        reason = str(request.data.get('reason') or '').strip()
        if not reason:
            return error('A reason for the correction is required.')
        if len(reason) > 500:
            return error('The reason can be at most 500 characters.')
        new_date = parse_date(str(request.data.get('effective_from') or ''))
        if new_date is None:
            return error('Enter the corrected effective date (YYYY-MM-DD).')
        try:
            config = correct_effective_date(config, new_date, reason=reason, user=request.user,
                                            ip_address=get_client_ip(request))
        except RevisionNotAllowed as exc:
            return error(str(exc), data={'errors': [str(exc)]})
        logger.info('Salary revision %s effective date corrected to %s by %s', config.pk, new_date, request.user.email)
        config = EmployeeSalaryConfig.objects.prefetch_related('components').get(pk=config.pk)
        return success('Effective date corrected. Recompute any open payroll run to apply it.',
                       EmployeeSalaryConfigSerializer(config).data)


class EmployeeSalaryHistoryView(APIView):
    """All salary config records for a specific employee (history)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, employee_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view salary history.', http_status=403)

        employee = _resolve_employee(employee_pk)
        if not employee:
            return error('Employee not found.', http_status=404)
        if not _is_admin(request.user) and not salary_employee_in_scope(request.user, employee):
            return error('Access denied.', http_status=403)

        configs = EmployeeSalaryConfig.objects.filter(
            employee=employee,
        ).select_related('salary_structure', 'template_structure', 'created_by').prefetch_related(
            'components',
        ).order_by('-effective_from', '-created_at')

        serializer = EmployeeSalaryConfigSerializer(configs, many=True)
        return success('Salary history retrieved.', serializer.data)
