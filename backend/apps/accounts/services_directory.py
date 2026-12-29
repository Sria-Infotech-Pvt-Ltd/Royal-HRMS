"""The Employee Directory's list with chosen columns: the fields one viewer may use, and the rows with only those values.

Who is listed is still decided by views.employees_list.directory_queryset (the viewer's scope and the toolbar filters); this
module adds the "+ Add filter" conditions, the sort and the columns on top. Shared by the table and the Excel export.
"""
from __future__ import annotations

import datetime
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db.models import Prefetch, QuerySet

from apps.accounts.models import User
from apps.accounts.services_directory_base import CATEGORIES, DEFAULT_COLUMNS, PINNED_KEYS, SALARY, DirectoryField
from apps.accounts.services_directory_filters import MAX_TEXT, NOT_SET, OPERATORS, DirectoryQueryError, known_field, parse_filters, parse_sort, refine
from apps.accounts.services_directory_sources import DirectoryRow, masked, model_field

# The toolbar's own filters, under the names GET /employees/ gives them.
TOOLBAR_KEYS = (
    'search', 'department', 'branch', 'status', 'employee_type', 'employment_stage', 'account_status', 'account_access', 'onboarding_stage',
)
MAX_COLUMNS = 60
_MAX_OPTIONS = 500

# What the table's fixed parts (name, badge, row menu) need about a person, whatever the columns: no protected data.
_ROW_KEYS = (
    'id', 'uuid', 'employee_id', 'first_name', 'last_name', 'full_name', 'email', 'phone', 'profile_photo_url', 'department', 'designation',
    'branch', 'employee_type', 'date_of_joining', 'is_active', 'status', 'awaiting_activation', 'needs_onboarding_data', 'employment_status',
    'confirmation_date', 'internship', 'last_working_day', 'org_unit_name', 'org_unit_parent_name', 'reporting_manager', 'employment_stage',
    'employment_stage_label', 'date_missing', 'account_status', 'account_locked', 'account_access', 'login_disabled', 'onboarding_stage',
)


@dataclass(frozen=True)
class DirectoryRequest:
    """What directory_queryset() reads from an HTTP request, for callers whose filters arrive in the body instead of the URL
    (a search is often a name or an email, which must not end up in access logs)."""
    user: User
    query_params: Mapping[str, str]


# ── Reading the request ────────────────────────────────────────────────────────

def parse_toolbar(raw: Any) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict) or not set(raw) <= set(TOOLBAR_KEYS):
        raise DirectoryQueryError('The directory filters are not valid.')
    if not all(isinstance(value, str) and len(value) <= MAX_TEXT and '\x00' not in value for value in raw.values()):
        raise DirectoryQueryError('The directory filters are not valid.')
    return {key: value for key, value in raw.items() if value}


def parse_columns(raw: Any, fields: Mapping[str, DirectoryField]) -> list[DirectoryField]:
    if not isinstance(raw, list) or len(raw) > MAX_COLUMNS:
        raise DirectoryQueryError(f'Choose up to {MAX_COLUMNS} columns.')
    return [known_field(fields, key) for key in dict.fromkeys(key if isinstance(key, str) else None for key in raw)]


def employees_for(user: User, fields: Mapping[str, DirectoryField], data: Mapping[str, Any], toolbar: Mapping[str, str] | None = None) -> QuerySet:
    """The employees a request asks for, in its order: the viewer's scope, the toolbar, then the added filters and the sort."""
    from apps.accounts.views.employees_list import directory_queryset

    filters, sort = parse_filters(data.get('filters'), fields), parse_sort(data.get('sort'), fields)
    listed = directory_queryset(DirectoryRequest(user, parse_toolbar(data.get('toolbar')) if toolbar is None else toolbar))
    if isinstance(listed, str):
        raise DirectoryQueryError(listed)
    return refine(listed, filters, sort)


# ── The fields a viewer may use ────────────────────────────────────────────────

def _options(item: DirectoryField, everyone: QuerySet) -> list[dict]:
    source = item.source
    if source.has_dynamic_choices:
        people = everyone.order_by().select_related(None).prefetch_related(None)
        path = source.paths[0] if source.paths else 'directory_value'
        if source.expression is not None:
            people = people.annotate(directory_value=source.expression(everyone))
        found = set(people.values_list(path, flat=True).distinct()[:_MAX_OPTIONS])
        names, can_be_blank = sorted((name for name in found if name), key=str.lower), bool(found & {None, ''})
        options = [{'value': name, 'label': name} for name in names]
    else:
        options = [{'value': value, 'label': label} for value, label in source.filter_choices]
        can_be_blank = bool(options) and not source.choices and not source.is_yes_no and model_field(source.paths[0]).blank
    return [*options, {'value': NOT_SET, 'label': 'Not set'}] if can_be_blank else options


def field_catalogue(fields: Mapping[str, DirectoryField], everyone: QuerySet) -> dict:
    """The column chooser and "+ Add filter", with only what this viewer may use: a protected field is not even named."""
    def describe(item: DirectoryField) -> dict:
        return {
            'key': item.key, 'label': item.label, 'kind': item.filter_kind, 'operators': list(OPERATORS.get(item.filter_kind, ())),
            'options': _options(item, everyone), 'is_sortable': item.is_sortable, 'is_sensitive': item.permission is not None,
            'is_masked': item.is_masked,
        }
    grouped = [
        {'key': category, 'label': label, 'fields': [describe(item) for item in fields.values() if item.category == category]}
        for category, label in CATEGORIES
    ]
    return {
        'categories': [group for group in grouped if group['fields']],
        'default_columns': list(DEFAULT_COLUMNS), 'pinned': list(PINNED_KEYS), 'max_columns': MAX_COLUMNS,
    }


# ── The rows ───────────────────────────────────────────────────────────────────

def _with_related(employees: QuerySet, fields: Iterable[DirectoryField]) -> QuerySet:
    """Loads what the chosen fields read, once for all the rows, and nothing they do not."""
    from apps.accounts.models import EmployeeSkill
    from apps.payroll.models import EmployeeSalaryConfig

    wanted = {relation for item in fields for relation in item.source.prefetch}
    employees = employees.select_related(
        'profile', 'reporting_manager', 'hr', 'reporting_approver', 'dotted_line_manager', 'leave_plan',
    ).prefetch_related(*sorted(wanted - {'skills'}))
    if 'skills' in wanted:
        employees = employees.prefetch_related(Prefetch(
            'skills', queryset=EmployeeSkill.objects.select_related('skill').order_by('created_at', 'id'), to_attr='directory_skills'))
    if any(item.category == SALARY for item in fields):
        employees = employees.prefetch_related(Prefetch(
            'salary_configs', to_attr='directory_salaries',
            # Same rule as payroll's current_salary_config: the newest active record.
            queryset=EmployeeSalaryConfig.objects.filter(is_active=True).select_related('salary_structure').order_by('-effective_from', '-created_at'),
        ))
    return employees


def directory_rows(employees: QuerySet, fields: list[DirectoryField]) -> list[DirectoryRow]:
    from apps.accounts.views.shared import _employee_dict

    page_cache: dict = {}
    rows = []
    for user in _with_related(employees, fields):
        skills: dict = {'primary': [], 'secondary': []}
        for entry in getattr(user, 'directory_skills', []):
            skills['primary' if entry.is_primary else 'secondary'].append(entry.skill.name if entry.skill_id else entry.skill_text)
        rows.append(DirectoryRow(
            user=user, data=_employee_dict(user, page_cache=page_cache), profile=getattr(user, 'profile', None),
            salary=next(iter(getattr(user, 'directory_salaries', [])), None), skills=skills,
        ))
    return rows


def _cell(item: DirectoryField, row: DirectoryRow) -> Any:
    value = item.read(row)
    if item.is_masked:
        return masked(value)
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, 'f')
    return '' if value is None else value


def table_rows(employees: QuerySet, columns: list[DirectoryField]) -> list[dict]:
    """The rows of one page: the fixed parts, and under `values` only the chosen columns."""
    return [
        {**{key: row.data[key] for key in _ROW_KEYS if key in row.data}, 'values': {item.key: _cell(item, row) for item in columns}}
        for row in directory_rows(employees, columns)
    ]
