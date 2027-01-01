"""
Confirmation after probation: the dialog's data, live pay preview, document previews, and what follows (apply now, resend, cancel).

Everything here needs employees.confirm and the employee inside the caller's branch scope. Anything that shows or writes pay also needs
payroll.view and payroll.edit (services_confirmation.REQUIRED_PERMISSIONS). The apply step itself is EmployeeConfirmView with the reason
"probation_completed", which calls apply_confirmation() below.
"""
from __future__ import annotations

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.letter_blocks import LetterError
from apps.accounts.models import EmployeeConfirmation, User
from apps.accounts.serializers_confirmation import ConfirmationApplySerializer, ConfirmationInputSerializer, confirmation_dict
from apps.accounts.services_confirmation import apply_scheduled_now, cancel, confirm, may_confirm
from apps.accounts.services_confirmation_delivery import DeliveryRefused, deliver
from apps.accounts.services_confirmation_letters import draw, facts_from_plan
from apps.accounts.services_confirmation_plan import CODES, ConfirmationPlan, ConfirmationRefused, build_plan, is_settled, lacks_internship_dates
from apps.accounts.throttles import ConfirmationPreviewRateThrottle, ConfirmationRateThrottle
from apps.accounts.views.letter_issue import _pdf
from apps.accounts.views.shared import _employee_out_of_branch_scope, _get_employee
from core.date_utils import format_date_display
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

PERMISSION = 'employees.confirm'
NOT_ALLOWED = 'You do not have permission to perform this action.'
NEEDS_PAY_ACCESS = 'Confirming after probation sets a salary. It needs permission to confirm employees and to view and edit salaries.'


def _form_error(errors: dict) -> Response:
    return error(str(next(iter(errors.values()))[0]), data={'errors': errors})


def _refusal(exc: ConfirmationRefused) -> Response:
    return error(exc.problems[0] if exc.problems else str(exc), data={'problems': exc.problems}, http_status=exc.http_status)


def _applied_message(confirmation: EmployeeConfirmation) -> str:
    message = f'Employee confirmed. Employee ID: {confirmation.new_employee_id}. The documents are being e-mailed to {confirmation.employee.email}.'
    if confirmation.effective_date > timezone.localdate():
        message += f' The new salary counts from {format_date_display(confirmation.effective_date)}.'
    return message


def apply_confirmation(request, employee: User) -> Response:
    """The final Apply of the dialog. Sending the same request_key again returns the first result."""
    if not may_confirm(request.user):
        return error(NEEDS_PAY_ACCESS, http_status=status.HTTP_403_FORBIDDEN)
    form = ConfirmationApplySerializer(data=request.data)
    if not form.is_valid():
        return _form_error(form.errors)
    values = form.validated_data
    try:
        confirmation, is_new = confirm(
            employee, request.user, request_key=values['request_key'], effective_date=values['effective_date'], annual_ctc=values['annual_ctc'],
            structure=values.get('salary_structure'), designation=values.get('designation') or None,
            internship_dates=values['internship_dates'], remarks=(values.get('remarks') or '').strip(), apply_now=values['apply_now'],
            ip_address=get_client_ip(request),
        )
    except ConfirmationRefused as exc:
        return _refusal(exc)
    confirmation.refresh_from_db()
    if confirmation.status == EmployeeConfirmation.STATUS_SCHEDULED:
        message = f'Nothing has changed yet. The employee will be confirmed on {format_date_display(confirmation.effective_date)}.'
    else:
        message = _applied_message(confirmation)
    return success(message, data={'confirmation': confirmation_dict(confirmation, can_see_pay=True)},
                   http_status=status.HTTP_201_CREATED if is_new else status.HTTP_200_OK)


class _ConfirmationView(APIView):
    permission_classes = [IsAuthenticated]

    def _target(self, request, employee_id: str, *, needs_pay: bool = True) -> tuple[User | None, Response | None]:
        if not has_perm(request.user, PERMISSION):
            return None, error(NOT_ALLOWED, http_status=status.HTTP_403_FORBIDDEN)
        if needs_pay and not may_confirm(request.user):
            return None, error(NEEDS_PAY_ACCESS, http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return None, error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return employee, None

    def _plan(self, request, employee: User) -> tuple[ConfirmationPlan | None, Response | None]:
        form = ConfirmationInputSerializer(data=request.data)
        if not form.is_valid():
            return None, _form_error(form.errors)
        values = form.validated_data
        return build_plan(employee, effective_date=values['effective_date'], annual_ctc=values['annual_ctc'],
                          structure=values.get('salary_structure'), designation=values.get('designation') or None,
                          internship_dates=values['internship_dates']), None


def _structures(employee: User) -> tuple[list[dict], str | None]:
    from apps.payroll.models import SalaryStructure
    from apps.payroll.services_salary_assignment import resolve_structure_for_employee

    chosen = resolve_structure_for_employee(employee)
    rows = [{'id': str(row.pk), 'name': row.name} for row in SalaryStructure.objects.filter(is_active=True).order_by('name')]
    return rows, str(chosen) if chosen else None


class EmployeeConfirmationView(_ConfirmationView):
    """GET what the dialog needs to start, and the employee's latest confirmation with its letters."""
    def get(self, request, employee_id: str):
        employee, problem = self._target(request, employee_id, needs_pay=False)
        if problem:
            return problem
        can_apply = may_confirm(request.user) and request.user.pk != employee.pk
        structures, chosen = _structures(employee) if can_apply else ([], None)
        latest = (EmployeeConfirmation.objects.filter(employee=employee).exclude(status=EmployeeConfirmation.STATUS_CANCELLED)
                  .select_related('created_by').first())
        return success('Confirmation details retrieved.', data={
            'can_apply': can_apply, 'is_confirmed': is_settled(employee),
            'needs_internship_dates': lacks_internship_dates(employee), 'date_of_joining': employee.date_of_joining,
            'designation': employee.designation or '', 'structures': structures, 'default_structure': chosen,
            'confirmation': confirmation_dict(latest, can_see_pay=has_perm(request.user, 'payroll.view')) if latest else None,
        })


def _plan_dict(plan: ConfirmationPlan) -> dict:
    employee, breakup = plan.employee, plan.breakup
    warnings = [issue['message'] for issue in breakup.get('issues', []) if issue.get('severity') != 'error']
    return {
        'problems': plan.problems, 'warnings': [*warnings, *plan.notes],
        'employee': {'name': employee.full_name, 'employee_id': employee.employee_id, 'employment_type': employee.employee_type,
                     'employment_status': employee.employment_status,
                     'designation': employee.designation, 'email': employee.email},
        'gets_new_id': plan.gets_new_id, 'documents': plan.documents, 'structure': plan.structure.name if plan.structure else '',
        'internship': {'start': plan.internship.start.isoformat(), 'end': plan.internship.end.isoformat(), 'role': plan.internship.role} if plan.internship else None,
        'breakup': {key: breakup[key] for key in ('summary', 'earnings', 'employer_contributions', 'employee_deductions')} if breakup else None,
    }


class EmployeeConfirmationPreviewView(_ConfirmationView):
    """POST {effective_date, annual_ctc, salary_structure?} -> the breakup payroll calculates and every reason this cannot go ahead."""
    throttle_classes = [ConfirmationPreviewRateThrottle]

    def post(self, request, employee_id: str):
        employee, problem = self._target(request, employee_id)
        if problem:
            return problem
        plan, problem = self._plan(request, employee)
        return problem or success('Confirmation preview calculated.', data=_plan_dict(plan))


class EmployeeConfirmationDocumentPreviewView(_ConfirmationView):
    """POST the same fields -> one of the PDFs as it would be sent. Nothing is saved."""
    throttle_classes = [ConfirmationPreviewRateThrottle]

    def post(self, request, employee_id: str, kind: str):
        employee, problem = self._target(request, employee_id)
        if problem:
            return problem
        if kind not in CODES:
            return error('That document does not exist.', http_status=status.HTTP_404_NOT_FOUND)
        plan, problem = self._plan(request, employee)
        if problem:
            return problem
        if plan.problems:
            return _refusal(ConfirmationRefused(plan.problems))
        if kind not in plan.documents:
            return error('This document is not sent: it is switched off, or the employee has no completed internship.')
        try:
            file_name, pdf = draw(kind, employee, facts_from_plan(plan))
        except LetterError as exc:
            return error(str(exc))
        return _pdf(file_name, pdf, 'inline')


class EmployeeConfirmationResendView(_ConfirmationView):
    """POST -> e-mail the letters again, now. The PDFs are drawn again from the templates, with the details of the confirmation."""
    throttle_classes = [ConfirmationRateThrottle]

    def post(self, request, employee_id: str):
        employee, problem = self._target(request, employee_id)
        if problem:
            return problem
        latest = EmployeeConfirmation.objects.filter(employee=employee, status=EmployeeConfirmation.STATUS_APPLIED).first()
        if latest is None:
            return error('This employee has no confirmation letters to send.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            sent = deliver(latest.pk, sent_by=request.user, is_manual=True, ip_address=get_client_ip(request))
        except DeliveryRefused as exc:
            return error(str(exc), http_status=status.HTTP_409_CONFLICT)
        if sent.email_state != EmployeeConfirmation.EMAIL_SENT:
            return error(sent.email_error)
        return success('The letters were e-mailed.', data=confirmation_dict(sent, can_see_pay=True))


class _ScheduledConfirmationView(_ConfirmationView):
    """POST -> do `decide` with the employee's scheduled confirmation."""
    throttle_classes = [ConfirmationRateThrottle]

    def post(self, request, employee_id: str):
        employee, problem = self._target(request, employee_id)
        if problem:
            return problem
        waiting = EmployeeConfirmation.objects.filter(employee=employee, status=EmployeeConfirmation.STATUS_SCHEDULED).first()
        if waiting is None:
            return error('This employee has no scheduled confirmation.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            return success(self.decide(waiting, request.user, get_client_ip(request)))
        except ConfirmationRefused as exc:
            return _refusal(exc)

    def decide(self, waiting: EmployeeConfirmation, actor: User, ip_address: str | None) -> str:
        raise NotImplementedError


class EmployeeConfirmationCancelView(_ScheduledConfirmationView):
    """Take it back before its date."""
    def decide(self, waiting: EmployeeConfirmation, actor: User, ip_address: str | None) -> str:
        cancel(waiting, actor, ip_address)
        return 'The scheduled confirmation was cancelled.'


class EmployeeConfirmationApplyNowView(_ScheduledConfirmationView):
    """Do not wait for its date."""
    def decide(self, waiting: EmployeeConfirmation, actor: User, ip_address: str | None) -> str:
        return _applied_message(apply_scheduled_now(waiting, actor, ip_address))
