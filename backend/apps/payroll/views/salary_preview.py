from datetime import date
from decimal import Decimal, InvalidOperation

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.payroll.models import SalaryStructure
from apps.payroll.services_ctc_preview import PreviewRefused, preview_ctc
from apps.payroll.views.shared import _is_admin
from core.permissions import has_perm as _has_perm
from core.responses import error, success


def _decimal(value, label):
    try:
        return Decimal(str(value)), None
    except (InvalidOperation, TypeError, ValueError):
        return None, error(f'{label} must be a number.', data={'errors': {label.lower().replace(' ', '_'): [f'{label} must be a number.']}})


def _branch(request, employee):
    from apps.branch.models import Branch

    branch_id = request.data.get('branch')
    if branch_id:
        return Branch.objects.select_related('state').filter(pk=branch_id).first()
    branch_name = request.data.get('branch_name') or (employee.branch if employee is not None else '')
    if branch_name:
        return Branch.objects.select_related('state').filter(branch_name=branch_name).first()
    return None


def _employee(request):
    from apps.accounts.models import User

    employee_id = request.data.get('employee')
    if not employee_id:
        return None
    return User.objects.select_related('profile').filter(pk=employee_id).first()


class SalaryPreviewView(APIView):
    """CTC breakdown preview from the payroll engine itself (services_ctc_preview): the Update CTC modal, the Hire
    wizard's Basic Pay step and the Edit record dialog. Nothing is saved."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # employees.create: the Hire wizard, previewing pay for someone not hired yet. payroll.edit: payroll editing an
        # existing employee's CTC. Either is enough to preview a breakdown.
        if not (_has_perm(request.user, 'employees.create') or _has_perm(request.user, 'payroll.edit')):
            return error('You do not have permission to perform this action.', http_status=403)
        if not request.data.get('annual_ctc'):
            return error('Annual CTC is required.', data={'errors': {'annual_ctc': ['Annual CTC is required.']}})
        annual_ctc, problem = _decimal(request.data.get('annual_ctc'), 'Annual CTC')
        if problem:
            return problem
        variable, problem = _decimal(request.data.get('annual_variable_pay') or 0, 'Annual variable pay')
        if problem:
            return problem
        overrides = request.data.get('earnings_override') or None
        if overrides is not None and not isinstance(overrides, dict):
            return error('earnings_override must be an object.')
        as_of = None
        if request.data.get('effective_from'):
            try:
                # The later of the record's start and today: the preview shows what this CTC pays from now on (or from a
                # future start), as the payroll run will. A record that started years ago is not shown under the rules of
                # its start date (e.g. basic-only PF on the old 15,000 ceiling), which no payroll will apply again.
                as_of = max(date.fromisoformat(str(request.data['effective_from'])), date.today())
            except ValueError:
                return error('Effective from must be a date (YYYY-MM-DD).')
        structure_id = request.data.get('salary_structure')
        structure = SalaryStructure.objects.filter(pk=structure_id, is_active=True).first() if structure_id else None
        employee = _employee(request)
        if employee is not None and not _is_admin(request.user) and employee.branch != request.user.branch:
            return error('Employee not found.', http_status=404)
        try:
            breakdown = preview_ctc(
                annual_ctc=annual_ctc, annual_variable_pay=variable, structure=structure,
                branch=_branch(request, employee), employee=employee, as_of=as_of, overrides=overrides,
            )
        except PreviewRefused as exc:
            return error(str(exc))
        return success('Salary breakdown calculated.', breakdown)
