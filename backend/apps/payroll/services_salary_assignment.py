"""Saving a new salary revision, shared by Salary Setup (EmployeeSalaryConfigListView.post) and an approved appraisal
increment, so both go through exactly the same eligibility, validation, unchanged-salary and effective-date rules. A new
record is always added; the ones before it keep their values and stay in force for their own period
(services_salary_timeline). It does not calculate pay. Historical corrections, recomputing and arrears are in
services_salary_impact, which saves through the same plan.
"""
import logging
from dataclasses import dataclass, field

from django.db import transaction

from core.responses import first_error
from apps.payroll.models import BranchPayrollConfig, EmployeeSalaryConfig, SalaryStructure
from apps.payroll.serializers import EmployeeSalaryConfigSerializer
from apps.payroll.services_salary_revision_rules import historical_date_error, revision_date_error
from apps.payroll.services_salary_setup_eligibility import is_salary_setup_eligible, not_eligible_message
from apps.payroll.services_salary_timeline import record_in_force, timelines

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


@dataclass
class SalaryRevisionPlan:
    """A checked salary change that has not been saved: what the impact preview shows is what saving stores."""
    serializer: EmployeeSalaryConfigSerializer | None = None
    records: list = field(default_factory=list)      # the timeline as stored, oldest first
    replaced: list = field(default_factory=list)     # stored records the new one is saved over (kept as history)
    current: EmployeeSalaryConfig | None = None
    is_historical: bool = False
    unchanged: EmployeeSalaryConfig | None = None    # the record that already pays exactly this
    error: str = ''
    error_data: dict = field(default_factory=dict)

    @property
    def effective_from(self):
        return self.serializer.validated_data['effective_from']

    @property
    def kept(self) -> list:
        return [record for record in self.records if record not in self.replaced]

    @property
    def is_latest(self) -> bool:
        return all(record.effective_from < self.effective_from for record in self.kept)

    def proposed_records(self) -> list:
        """The timeline as it will be once saved."""
        new = EmployeeSalaryConfig(**self.serializer.validated_data, is_historical_correction=self.is_historical)
        return sorted([*self.kept, new], key=lambda record: record.effective_from)


def plan_salary_revision(employee, data, *, historical=False) -> SalaryRevisionPlan:
    """Checks `data` (the Salary Setup payload) as a new salary record for `employee`, without saving anything."""
    if not is_salary_setup_eligible(employee):
        return SalaryRevisionPlan(error=not_eligible_message(employee))
    data = data.copy()
    data['employee'] = str(employee.id)
    if not data.get('salary_structure'):
        default_structure_id = resolve_structure_for_employee(employee)
        if default_structure_id:
            data['salary_structure'] = str(default_structure_id)
    serializer = EmployeeSalaryConfigSerializer(data=data)
    if not serializer.is_valid():
        return SalaryRevisionPlan(error=first_error(serializer.errors))
    validated = serializer.validated_data
    records = timelines([employee.pk]).get(employee.pk, [])
    current = current_salary_config(employee)
    plan = SalaryRevisionPlan(serializer=serializer, records=records, current=current, is_historical=historical)
    starts = validated['effective_from']
    # Saving the salary the employee already has changes nothing, so it must not add a revision: the history would
    # fill with identical copies of the same record.
    compared = record_in_force(records, starts) if historical else current
    if compared and is_unchanged(compared, validated):
        plan.unchanged = compared
        return plan
    if historical:
        problem = historical_date_error(employee, starts, records)
        if not problem and not (validated.get('reason_note') or '').strip():
            plan.error = 'Say why this historical correction is made.'
            plan.error_data = {'errors': {'reason_note': [plan.error]}}
            return plan
        plan.replaced = [record for record in records if record.effective_from == starts]
    else:
        problem = revision_date_error(employee, starts, current)
        plan.replaced = [record for record in records if record.effective_from >= starts]
    if problem:
        plan.error = problem
        plan.error_data = {'errors': {'effective_from': [problem]}}
        if not historical and historical_date_error(employee, starts, records) is None:
            plan.error_data['requires_historical'] = True
    return plan


def store_salary_revision(plan: SalaryRevisionPlan, actor) -> EmployeeSalaryConfig:
    """Saves a checked plan. No stored salary is edited or deleted: a record saved over is only marked as replaced."""
    employee = plan.serializer.validated_data['employee']
    is_latest = plan.is_latest
    with transaction.atomic():
        EmployeeSalaryConfig.objects.filter(pk__in=[record.pk for record in plan.replaced]).update(
            is_superseded=True, is_active=False,
        )
        if is_latest:
            EmployeeSalaryConfig.objects.filter(employee=employee, is_active=True).update(is_active=False)
        config = plan.serializer.save(
            is_active=is_latest, is_historical_correction=plan.is_historical, created_by=actor, modified_by=actor,
        )
    logger.info('Salary config %s created for employee %s by user %s', config.pk, employee.pk, actor.pk)
    return config


def save_salary_revision(employee, data, actor) -> SalaryRevisionResult:
    """Validate and save `data` (the Salary Setup payload) as `employee`'s new salary record: an ordinary revision."""
    with transaction.atomic():
        # One salary change at a time per employee, so two saves cannot both follow the same record.
        type(employee).objects.select_for_update(of=('self',)).get(pk=employee.pk)
        plan = plan_salary_revision(employee, data)
        if plan.error:
            return SalaryRevisionResult(error=plan.error, error_data=plan.error_data)
        if plan.unchanged:
            return SalaryRevisionResult(config=plan.unchanged, unchanged=True)
        return SalaryRevisionResult(config=store_salary_revision(plan, actor))
