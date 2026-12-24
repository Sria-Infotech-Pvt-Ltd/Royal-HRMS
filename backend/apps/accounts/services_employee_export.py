"""Builds the Employee Directory's Excel file: one row per employee, one column per chosen field (services_employee_export_fields).

Who is exported: employees whose onboarding is submitted or complete, inside BOTH the directory's own scope and filters and
core.access.employees_in_scope (default-deny: an actor with no scope exports nobody). Reads only; nothing is created or changed.
"""
from __future__ import annotations

import datetime
import io
from decimal import Decimal

from django.db.models import Prefetch, QuerySet
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from apps.accounts.models import User
from apps.accounts.services_employee_export_fields import SALARY, ExportField, ExportRow
from core.access import employees_in_scope

EXPORT_MAX_ROWS = 5000
ONBOARDED_STATUSES = (User.ONBOARDING_SUBMITTED, User.ONBOARDING_COMPLETE)
XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

_CELL_TEXT_MAX = 32767      # Excel's own limit
_WIDTH_RANGE = (12, 45)


def exportable(directory: QuerySet, viewer: User) -> QuerySet:
    """The employees of a filtered directory queryset that `viewer` may export."""
    in_scope = User.objects.filter(employees_in_scope(viewer)).values('pk')
    return directory.filter(onboarding_status__in=ONBOARDED_STATUSES, pk__in=in_scope)


def _rows(employees: QuerySet, needs_salary: bool) -> list[ExportRow]:
    from apps.accounts.models import EmployeeSkill
    from apps.accounts.views.shared import _employee_dict
    from apps.payroll.models import EmployeeSalaryConfig

    employees = employees.select_related('leave_plan').prefetch_related(
        'education_records', 'experience_records', 'family_members', 'epf_nominees__family_member',
        Prefetch('skills', queryset=EmployeeSkill.objects.select_related('skill').order_by('created_at', 'id'), to_attr='export_skills'),
    )
    if needs_salary:
        employees = employees.prefetch_related(Prefetch(
            'salary_configs', to_attr='export_salaries',
            # Same rule as payroll's current_salary_config: the newest active record.
            queryset=EmployeeSalaryConfig.objects.filter(is_active=True).select_related('salary_structure').order_by('-effective_from', '-created_at'),
        ))
    page_cache: dict = {}
    rows = []
    for user in employees:
        skills: dict = {'primary': [], 'secondary': []}
        for skill in user.export_skills:
            skills['primary' if skill.is_primary else 'secondary'].append(skill.skill.name if skill.skill_id else skill.skill_text)
        rows.append(ExportRow(
            user=user, data=_employee_dict(user, page_cache=page_cache), profile=getattr(user, 'profile', None),
            salary=next(iter(getattr(user, 'export_salaries', [])), None), skills=skills,
        ))
    return rows


def _write(cell, value) -> int:
    """Puts a value in a cell with the right type; returns its display length. Text is always stored as text, so a value typed by
    an employee ("=...", "+91...") can never run as a formula, and long numbers keep every digit."""
    if value is None or value == '':
        return 0
    if isinstance(value, bool):
        value = 'Yes' if value else 'No'
    if isinstance(value, datetime.date):
        cell.value, cell.number_format = value, 'DD-MM-YYYY'
        return 10
    if isinstance(value, (int, Decimal)):
        cell.value = value
        if isinstance(value, Decimal) and value >= 1000:
            cell.number_format = '#,##0.00'
        return len(str(value)) + 3
    text = ILLEGAL_CHARACTERS_RE.sub('', str(value))[:_CELL_TEXT_MAX]
    cell.value = text
    cell.data_type = 's'
    return len(text)


def build_workbook(employees: QuerySet, fields: list[ExportField]) -> tuple[bytes, list[str]]:
    """The .xlsx file and the ids of the employees it holds."""
    rows = _rows(employees, needs_salary=any(item.category == SALARY for item in fields))
    book = Workbook()
    sheet = book.active
    sheet.title = 'Employees'
    for column, item in enumerate(fields, start=1):
        header = sheet.cell(row=1, column=column)
        width = _write(header, item.label)
        header.font = Font(bold=True, color='FFFFFF')
        header.fill = PatternFill('solid', fgColor='5B21B6')
        header.alignment = Alignment(vertical='center')
        for index, row in enumerate(rows, start=2):
            width = max(width, _write(sheet.cell(row=index, column=column), item.read(row)))
        sheet.column_dimensions[get_column_letter(column)].width = min(max(width + 2, _WIDTH_RANGE[0]), _WIDTH_RANGE[1])
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    out = io.BytesIO()
    book.save(out)
    return out.getvalue(), [str(row.user.pk) for row in rows]
