"""Saving a new salary revision, shared by Salary Setup (EmployeeSalaryConfigListView.post) and an approved appraisal
increment, so both go through exactly the same eligibility, validation, unchanged-salary and effective-date rules and the
same "switch off the current record, add the new one" history. Moved here unchanged from the Salary Setup view; it does
not calculate pay: the payroll engine reads the saved record as it always has.
"""
import logging
from dataclasses import dataclass, field

from django.db import transaction

from core.responses import first_error
from apps.payroll.models import BranchPayrollConfig, EmployeeSalaryConfig, SalaryStructure
from apps.payroll.serializers import EmployeeSalaryConfigSerializer
from apps.payroll.services_salary_revision_rules import revision_date_error
from apps.payroll.services_salary_setup_eligibility import is_salary_setup_eligible, not_eligible_message

logger = logging.getLogger(__name__)

# The values that make one salary record different from another. (effective_from alone does not: the same pay, dated
# differently, is still the same pay.)
COMPARED_FIELDS = (
    'annual_ctc', 'annual_variable_pay', 'salary_structure', 'pay_scale_group', 'pay_scale_level', 'basic_percent',
    'earnings_override',
)


@dataclass
class SalaryRevisionResult:
    config: EmployeeSalaryConfig | None = None
    unchanged: bool = False
    error: str = ''
    error_data: dict = field(default_factory=dict)


def resolve_structure_for_employee(employee):
    branch_structure = BranchPayrollConfig.objects.filter(
        branch__branch_name=employee.branch,
        salary_structure__is_active=True,
    ).values_list('salary_structure_id', flat=True).first()
    if branch_structure:
        return branch_structure
    return SalaryStructure.objects.filter(is_default=True, is_active=True).values_list('id', flat=True).first()


def is_unchanged(current, validated) -> bool:
    """True when saving `validated` would just repeat `current`. Only fields actually sent are compared."""
    for name in COMPARED_FIELDS:
        if name not in validated:
            continue
        new_value = validated[name]
        old_value = getattr(current, name)
        if name == 'salary_structure':
            # An omitted/blank structure means "use the default", which is what the record already resolves to.
            if new_value is None:
                continue
            if getattr(new_value, 'pk', new_value) != current.salary_structure_id:
                return False
        elif new_value != old_value:
            return False
    return True


def current_salary_config(employee) -> EmployeeSalaryConfig | None:
    return (EmployeeSalaryConfig.objects.filter(employee=employee, is_active=True)
            .order_by('-effective_from', '-created_at').first())


def save_salary_revision(employee, data, actor) -> SalaryRevisionResult:
    """Validate and save `data` (the Salary Setup payload) as `employee`'s new salary record."""
    if not is_salary_setup_eligible(employee):
        return SalaryRevisionResult(error=not_eligible_message(employee))
    data = data.copy()
    data['employee'] = str(employee.id)
    if not data.get('salary_structure'):
        default_structure_id = resolve_structure_for_employee(employee)
        if default_structure_id:
            data['salary_structure'] = str(default_structure_id)
    serializer = EmployeeSalaryConfigSerializer(data=data)
    if not serializer.is_valid():
        return SalaryRevisionResult(error=first_error(serializer.errors))
    employee = serializer.validated_data['employee']
    # Saving the salary the employee already has changes nothing, so it must not add a revision: the history would
    # fill with identical copies of the same record.
    current = current_salary_config(employee)
    if current and is_unchanged(current, serializer.validated_data):
        return SalaryRevisionResult(config=current, unchanged=True)
    date_problem = revision_date_error(employee, serializer.validated_data['effective_from'], current)
    if date_problem:
        return SalaryRevisionResult(error=date_problem, error_data={'errors': {'effective_from': [date_problem]}})
    with transaction.atomic():
        # Deactivate any existing active config for this employee
        EmployeeSalaryConfig.objects.filter(employee=employee, is_active=True).update(is_active=False)
        config = serializer.save()
    logger.info('Salary config created for %s (CTC ₹%s) by %s', employee.full_name, config.annual_ctc, actor.email)
    return SalaryRevisionResult(config=config)
