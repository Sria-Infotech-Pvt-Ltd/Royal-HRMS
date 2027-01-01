"""Issue a PDF letter to an employee from their record: see what can be issued, preview it with their details, issue it (and email it), download past ones."""
import logging

from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.letter_blocks import LetterError
from apps.accounts.models import AuditLog, IssuedLetter, LetterTemplate
from apps.accounts.services_letter_issue import available_letters, draw_for_employee, issue_letter, needs_salary
from apps.accounts.views.shared import _employee_out_of_branch_scope, _get_employee
from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)

PERMISSION = 'employees.edit'
SALARY_PERMISSION = 'payroll.view'


def _pdf(file_name: str, content: bytes, disposition: str) -> HttpResponse:
    response = HttpResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = f'{disposition}; filename="{file_name.encode("ascii", "ignore").decode() or "letter.pdf"}"'
    response['Cache-Control'] = 'no-store'
    return response


def _kept_letters(employee):
    """Letters whose PDF is kept. A confirmation only notes that its documents were sent: they are drawn from the templates every time."""
    return IssuedLetter.objects.filter(employee=employee, confirmation__isnull=True)


class _EmployeeLetterView(APIView):
    permission_classes = [IsAuthenticated]

    def _employee(self, request, employee_id):
        if not has_perm(request.user, PERMISSION):
            return None, error('You do not have permission to issue letters.', http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return None, error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return employee, None

    def _template(self, request, code):
        template = LetterTemplate.objects.filter(code=code, is_active=True).first()
        if template is None:
            return None, error('That letter is not available.', http_status=status.HTTP_404_NOT_FOUND)
        if needs_salary(template) and not has_perm(request.user, SALARY_PERMISSION):
            return None, error('This letter includes salary details, which you are not allowed to see.', http_status=status.HTTP_403_FORBIDDEN)
        return template, None


class EmployeeLettersView(_EmployeeLetterView):
    """GET what can be issued to this employee and what has been issued so far."""
    def get(self, request, employee_id):
        employee, problem = self._employee(request, employee_id)
        if problem:
            return problem
        can_see_salary = has_perm(request.user, SALARY_PERMISSION)
        available = [{'code': t.code, 'name': t.name, 'letter_type': t.letter_type} for t in available_letters() if can_see_salary or not needs_salary(t)]
        page, paginator = paginate(_kept_letters(employee).defer('pdf').select_related('issued_by'), request)
        issued = [{'id': str(i.pk), 'name': i.letter_name, 'version': i.template_version, 'issued_at': i.created_at,
                   'issued_by': i.issued_by.full_name if i.issued_by else '', 'emailed_to': i.emailed_to,
                   'can_open': can_see_salary or not i.has_salary} for i in page.object_list]
        return success('Letters retrieved.', data={'available': available, **paginated_data(paginator, page, issued)})


class EmployeeLetterPreviewView(_EmployeeLetterView):
    """POST -> the PDF with this employee's real details (not recorded)."""
    def post(self, request, employee_id, code):
        employee, problem = self._employee(request, employee_id)
        if problem:
            return problem
        template, problem = self._template(request, code)
        if problem:
            return problem
        try:
            file_name, pdf = draw_for_employee(template, employee, request.data.get('values'))
        except LetterError as exc:
            return error(str(exc))
        return _pdf(file_name, pdf, 'inline')


class EmployeeLetterIssueView(_EmployeeLetterView):
    """POST {send_email?, values?} issues the letter: the exact PDF is kept, and emailed to the employee when asked."""
    def post(self, request, employee_id, code):
        employee, problem = self._employee(request, employee_id)
        if problem:
            return problem
        template, problem = self._template(request, code)
        if problem:
            return problem
        try:
            record, email_problem = issue_letter(template, employee, request.user, request.data.get('values'), bool(request.data.get('send_email')))
        except LetterError as exc:
            return error(str(exc))
        AuditLog.objects.create(user=request.user, action='letter_issued', module='employees', object_id=str(employee.id),
                                changes={'employee_id': employee.employee_id, 'letter': template.code, 'version': template.version,
                                         'emailed': bool(record.emailed_to)}, ip_address=get_client_ip(request))
        message = 'Letter issued.' if not email_problem else f'Letter issued, but the email could not be sent: {email_problem}'
        if record.emailed_to:
            message = f'Letter issued and emailed to {record.emailed_to}.'
        return success(message, data={'id': str(record.pk), 'emailed': bool(record.emailed_to), 'email_problem': email_problem},
                       http_status=status.HTTP_201_CREATED)


class EmployeeIssuedLetterView(_EmployeeLetterView):
    """GET one issued letter's PDF, exactly as it was issued."""
    def get(self, request, employee_id, issued_id):
        employee, problem = self._employee(request, employee_id)
        if problem:
            return problem
        record = _kept_letters(employee).filter(pk=issued_id).first()
        if record is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        if record.has_salary and not has_perm(request.user, SALARY_PERMISSION):
            return error('This letter includes salary details, which you are not allowed to see.', http_status=status.HTTP_403_FORBIDDEN)
        AuditLog.objects.create(user=request.user, action='letter_downloaded', module='employees', object_id=str(employee.id),
                                changes={'employee_id': employee.employee_id, 'letter': record.letter_name}, ip_address=get_client_ip(request))
        return _pdf(record.file_name, bytes(record.pdf), 'attachment')
