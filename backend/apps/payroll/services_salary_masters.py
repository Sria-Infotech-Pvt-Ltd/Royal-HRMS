"""
Salary masters (new engine): structure checks, submit / cancel / copy, structure assignments and which one applies.

Submitted structures and assignments are never edited or deleted: a structure change is a new version (copy), an
assignment change is a new assignment from a later date, and a mistake is cancelled. Every create / submit / cancel /
copy is written to the audit log with codes and statuses only (never salary amounts).
"""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.structure_rules import StructureRow, check_rows

DEDUCTION_CATEGORIES = {PayComponent.CATEGORY_DEDUCTION, PayComponent.CATEGORY_STATUTORY}
ENABLED_FREQUENCIES = {PayStructure.FREQ_MONTHLY}   # the others are modelled; switched on when a run supports them


class MastersError(Exception):
    """A request the rules refuse. `problems` lists every reason (shown to the payroll admin as-is)."""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__('; '.join(self.problems))


def audit(user, action: str, obj, changes: dict | None = None) -> None:
    AuditLog.objects.create(
        user=user, action=action, module='payroll', object_id=str(obj.pk),
        changes={'object': type(obj).__name__, 'label': str(obj), **(changes or {})},
    )


# ── Structures ──────────────────────────────────────────────────────────────

def ordered_rows(structure) -> list[tuple[PayStructureComponent, PayComponent | None]]:
    """The structure's rows in evaluation order: earnings first, then deductions, each group by its sequence."""
    rows = list(structure.structure_components.all())
    masters = {c.code: c for c in PayComponent.objects.filter(code__in=[r.component_code for r in rows])}
    pairs = [(row, masters.get(row.component_code)) for row in rows]
    return sorted(pairs, key=lambda pair: (pair[1] is not None and pair[1].category in DEDUCTION_CATEGORIES, pair[0].order))


def row_formula(row: PayStructureComponent, component: PayComponent | None) -> str:
    if row.formula:
        return row.formula
    if component is not None and (row.calculation_method or component.calculation_method) == PayComponent.METHOD_FORMULA:
        return component.formula
    return ''


def row_condition(row: PayStructureComponent, component: PayComponent | None) -> str:
    return row.condition or (component.condition if component is not None else '')


def check_structure(structure) -> list[str]:
    """Every reason this structure cannot be submitted (empty = it can)."""
    pairs = ordered_rows(structure)
    if not pairs:
        return ['Add at least one component.']
    problems = []
    for row, component in pairs:
        if component is None:
            problems.append(f'{row.component_code}: there is no salary component with this abbreviation.')
        elif not component.is_active:
            problems.append(f'{component.name} ({component.code}): this component is inactive.')
    rows = [StructureRow(row.component_code, component.name if component else row.component_code,
                         row_formula(row, component), row_condition(row, component)) for row, component in pairs]
    problems += check_rows(rows)
    if structure.payroll_frequency not in ENABLED_FREQUENCIES:
        problems.append('Only monthly payroll is switched on for now; set the frequency to Monthly.')
    return problems


def submit_structure(structure, user) -> PayStructure:
    if structure.status != PayStructure.STATUS_DRAFT:
        raise MastersError('Only a draft structure can be submitted.')
    problems = check_structure(structure)
    if problems:
        raise MastersError(problems)
    structure.status, structure.submitted_at, structure.submitted_by = PayStructure.STATUS_PUBLISHED, timezone.now(), user
    structure.save(update_fields=['status', 'submitted_at', 'submitted_by', 'updated_at'])
    audit(user, 'salary_structure_submitted', structure, {'code': structure.code, 'version': structure.version})
    return structure


def cancel_structure(structure, user) -> PayStructure:
    if structure.status != PayStructure.STATUS_PUBLISHED:
        raise MastersError('Only a submitted structure can be cancelled.')
    in_use = EmployeeCompensation.objects.filter(pay_structure=structure, status=EmployeeCompensation.STATUS_SUBMITTED).count()
    if in_use:
        raise MastersError(f'{in_use} submitted assignment(s) use this structure. Cancel or replace them first.')
    structure.status, structure.cancelled_at, structure.cancelled_by = PayStructure.STATUS_RETIRED, timezone.now(), user
    structure.save(update_fields=['status', 'cancelled_at', 'cancelled_by', 'updated_at'])
    audit(user, 'salary_structure_cancelled', structure, {'code': structure.code})
    return structure


@transaction.atomic
def copy_structure(structure, user, code: str = '') -> PayStructure:
    """A new draft version of `structure` with the same rows (the way to change a submitted structure)."""
    code = (code or '').strip().upper() or _next_version_code(structure)
    if PayStructure.objects.filter(code=code).exists():
        raise MastersError(f'A structure with the code {code} already exists.')
    copy = PayStructure.objects.create(
        code=code, name=structure.name, description=structure.description, legal_entity=structure.legal_entity,
        currency=structure.currency, balancing_component_code=structure.balancing_component_code,
        ctc_definition_codes=structure.ctc_definition_codes, payroll_frequency=structure.payroll_frequency,
        version=structure.version + 1, copied_from=structure, status=PayStructure.STATUS_DRAFT,
    )
    PayStructureComponent.objects.bulk_create([
        PayStructureComponent(
            structure=copy, component_code=row.component_code, calculation_method=row.calculation_method,
            base_component_code=row.base_component_code, value=row.value, formula=row.formula, condition=row.condition,
            mandatory=row.mandatory, editable_per_employee=row.editable_per_employee,
            min_amount=row.min_amount, max_amount=row.max_amount, order=row.order,
        ) for row in structure.structure_components.all()
    ])
    audit(user, 'salary_structure_copied', copy, {'code': copy.code, 'copied_from': structure.code})
    return copy


def _next_version_code(structure) -> str:
    stem = structure.code.split('-V')[0]
    version = structure.version + 1
    while PayStructure.objects.filter(code=f'{stem}-V{version}').exists():
        version += 1
    return f'{stem}-V{version}'


# ── Assignments ─────────────────────────────────────────────────────────────

def submit_assignment(assignment, user) -> EmployeeCompensation:
    if assignment.status != EmployeeCompensation.STATUS_DRAFT:
        raise MastersError('Only a draft assignment can be submitted.')
    problems = []
    if assignment.pay_structure is None or assignment.pay_structure.status != PayStructure.STATUS_PUBLISHED:
        problems.append('Choose a submitted salary structure.')
    clash = EmployeeCompensation.objects.filter(
        employee=assignment.employee, effective_from=assignment.effective_from, status=EmployeeCompensation.STATUS_SUBMITTED,
    ).exclude(pk=assignment.pk).exists()
    if clash:
        problems.append('This employee already has a submitted assignment from this date. Cancel it first or pick another date.')
    if problems:
        raise MastersError(problems)
    assignment.status, assignment.submitted_at, assignment.submitted_by = EmployeeCompensation.STATUS_SUBMITTED, timezone.now(), user
    assignment.save(update_fields=['status', 'submitted_at', 'submitted_by', 'updated_at'])
    audit(user, 'salary_assignment_submitted', assignment,
          {'employee_id': assignment.employee.employee_id, 'structure': assignment.pay_structure.code,
           'from_date': assignment.effective_from.isoformat()})
    return assignment


def cancel_assignment(assignment, user) -> EmployeeCompensation:
    if assignment.status != EmployeeCompensation.STATUS_SUBMITTED:
        raise MastersError('Only a submitted assignment can be cancelled.')
    assignment.status, assignment.cancelled_at, assignment.cancelled_by = EmployeeCompensation.STATUS_CANCELLED, timezone.now(), user
    assignment.save(update_fields=['status', 'cancelled_at', 'cancelled_by', 'updated_at'])
    audit(user, 'salary_assignment_cancelled', assignment, {'employee_id': assignment.employee.employee_id})
    return assignment


def active_assignment(employee, on_date):
    """The assignment in force on `on_date`: the latest submitted one starting on or before it (None if there is none)."""
    return (
        EmployeeCompensation.objects
        .filter(employee=employee, status=EmployeeCompensation.STATUS_SUBMITTED, effective_from__lte=on_date)
        .select_related('pay_structure', 'income_tax_slab')
        .order_by('-effective_from', '-submitted_at', '-created_at')
        .first()
    )


# ── Where a component code is used (for the rename / delete / deactivate lock) ─────

def _mentions(source: str, code: str) -> bool:
    from apps.payroll.formula_engine import FormulaError, referenced_names
    try:
        return code in referenced_names(source)
    except FormulaError:
        return False


def code_usage(code: str) -> dict:
    """Every structure that has `code` as a row or uses it in a row formula/condition, and every other component whose
    formula/condition uses it. Cancelled structures are listed too (they are history that must stay readable)."""
    structures = {}
    for row in PayStructureComponent.objects.select_related('structure'):
        if row.component_code == code or _mentions(row.formula, code) or _mentions(row.condition, code):
            structures[row.structure.code] = row.structure.get_status_display()
    components = sorted(
        component.code for component in PayComponent.objects.exclude(code=code)
        if _mentions(component.formula, code) or _mentions(component.condition, code)
    )
    return {'structures': dict(sorted(structures.items())), 'components': components}


def usage_problem(code: str, action: str, include_drafts: bool = True) -> str | None:
    """Why `action` ("renamed", "deleted", "switched off") is refused for this code, or None when it is free."""
    usage = code_usage(code)
    blocking = {name: status for name, status in usage['structures'].items() if include_drafts or status == 'Submitted'}
    if not blocking and not (include_drafts and usage['components']):
        return None
    parts = [f'{name} ({status})' for name, status in blocking.items()]
    if include_drafts and usage['components']:
        parts.append('components ' + ', '.join(usage['components']))
    return f'{code} cannot be {action}: it is used by ' + '; '.join(parts) + '.'
