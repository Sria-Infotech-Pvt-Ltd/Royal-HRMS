"""
What confirming an employee would do, worked out before anything is saved. The dialog's live preview and the apply step use the same
plan, so what HR reviewed is what is stored. Every reason it cannot go ahead is listed in plan.problems, in words HR can act on.

Pay is never calculated here: the figures come from payroll's own engine (services_ctc_preview) and its rules for a new salary record.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import EmployeeCodeSeries, LetterTemplate, Placement, User
from apps.accounts.services_internship import CERTIFICATE_CODE, MAX_PERIOD_MONTHS, internship_end_date, is_intern
from core.date_utils import format_date_display

LETTER_CODE = 'confirmation-letter'
KIND_LETTER, KIND_CERTIFICATE = 'letter', 'certificate'
CODES = {KIND_LETTER: LETTER_CODE, KIND_CERTIFICATE: CERTIFICATE_CODE}
SALARY_NOTE = 'Confirmed after probation'


class ConfirmationRefused(Exception):
    """The confirmation cannot be saved. `problems` are safe to show to HR."""
    def __init__(self, problems: list[str], http_status: int = 400):
        self.problems, self.http_status = problems, http_status
        super().__init__(problems[0] if problems else 'This employee cannot be confirmed.')


@dataclass(frozen=True)
class InternshipFacts:
    start: date
    end: date
    role: str


@dataclass
class ConfirmationPlan:
    employee: User
    effective_date: date
    annual_ctc: Decimal
    structure: object | None = None
    breakup: dict = field(default_factory=dict)          # payroll's preview of this CTC
    internship: InternshipFacts | None = None
    closes_internship: bool = False                      # an intern whose internship is over: confirming also closes it
    gets_new_id: bool = True
    has_entered_internship: bool = False                 # its dates were typed in by HR, because the record has none
    documents: list[str] = field(default_factory=list)   # what is e-mailed: KIND_LETTER, KIND_CERTIFICATE
    notes: list[str] = field(default_factory=list)       # worth knowing, but no reason to stop
    problems: list[str] = field(default_factory=list)    # each one stops the confirmation


def position_on(employee: User, day: date):
    held = (Placement.objects.filter(employee=employee, effective_from__lte=day).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=day))
            .select_related('position').order_by('-effective_from').first())
    return held.position if held else None


def role_on(employee: User, day: date) -> str:
    """The title of the position held on `day`; the present designation when no position covers it."""
    position = position_on(employee, day)
    return (position.title if position else employee.designation) or 'Intern'


def lacks_internship_dates(employee: User) -> bool:
    """An intern, or somebody converted from an internship, whose record has no dates a certificate could state: none at all, or a joining
    date that was moved to the start of the employment. HR can then type the dates in when confirming."""
    is_converted = employee.internship_outcome == User.INTERNSHIP_OUTCOME_CONVERTED
    if not (is_intern(employee) or is_converted):
        return False
    planned_end = internship_end_date(employee)
    if planned_end is None:
        return True
    return is_converted and min(planned_end, employee.internship_outcome_date or planned_end) <= employee.date_of_joining


def completed_internship(employee: User, effective_date: date) -> InternshipFacts | None:
    """The internship printed on the certificate: only one that is on record and over by `effective_date`. An intern taken on early
    stopped being one on that day, so the certificate never claims more than was really done."""
    planned_end = internship_end_date(employee)
    if planned_end is None or lacks_internship_dates(employee):
        return None
    if employee.internship_outcome == User.INTERNSHIP_OUTCOME_CONVERTED:
        end = min(planned_end, employee.internship_outcome_date or planned_end)
    elif is_intern(employee) and not employee.internship_outcome and planned_end <= effective_date:
        end = planned_end
    else:
        return None
    # The day before the end: a new position usually starts on the very day the internship stops.
    return InternshipFacts(employee.date_of_joining, end, role_on(employee, end - timedelta(days=1)))


def _add_internship(plan: ConfirmationPlan, entered: tuple[date, date] | None) -> list[str]:
    """The internship for the certificate. The record always wins: typed dates only count where it has none, and must be possible."""
    plan.internship = completed_internship(plan.employee, plan.effective_date)
    if plan.internship is not None or entered is None or not lacks_internship_dates(plan.employee):
        return []
    start, end = entered
    if end <= start:
        return ['The internship must end after it starts. Check its dates.']
    if end > plan.effective_date:
        return ['The internship must be over by the effective date. Check its dates.']
    if end > start + relativedelta(months=MAX_PERIOD_MONTHS):
        return [f'An internship lasts at most {MAX_PERIOD_MONTHS} months. Check its dates.']
    plan.internship, plan.has_entered_internship = InternshipFacts(start, end, role_on(plan.employee, end - timedelta(days=1))), True
    return []


def is_settled(employee: User) -> bool:
    """Confirmed and permanent: nothing is left for this action to do. Imported interns and contract employees can be marked confirmed without
    being permanent; for them it still gives the permanent ID, the salary and the letters."""
    return employee.employment_status == User.EMPLOYMENT_STATUS_CONFIRMED and employee.employee_type == User.EMPLOYMENT_TYPE_PERMANENT


def _record_problems(plan: ConfirmationPlan, designation: str | None) -> list[str]:
    employee, problems = plan.employee, []
    if not employee.is_active:
        problems.append('This employee is no longer active.')
    elif employee.login_disabled:
        problems.append('This employee\'s account is disabled. Enable it first, then confirm the employee.')
    if is_settled(employee):
        problems.append('This employee is already confirmed and permanent. To change the salary, choose the action Pay change.')
    if not employee.email:
        problems.append('This employee has no registered e-mail address. Add it first: the letters are sent there.')
    if not employee.designation:
        problems.append('This employee has no position yet, so there is no designation to print. Assign their position first.')
    elif designation is not None and designation.strip() != employee.designation:
        problems.append('The designation comes from the employee\'s position. Change it with Change position, then confirm the employee.')
    if employee.date_of_joining and plan.effective_date < employee.date_of_joining:
        problems.append(f'This employee joined on {format_date_display(employee.date_of_joining)}. The effective date cannot be earlier.')
    if is_intern(employee) and not employee.internship_outcome:
        end = internship_end_date(employee)
        if end is not None and end > plan.effective_date:
            problems.append(f'The internship runs until {format_date_display(end)}. Choose a later effective date, or convert the intern first.')
    return problems


def _payroll_gaps(branch) -> list[str]:
    """Rules payroll needs that nobody has set up. Without them the engine would quietly count zero, so the confirmation stops here."""
    from apps.payroll.models import PayrollSettings, StatutoryConfig

    if branch is None:
        return ['This employee has no branch, so payroll does not know which rules apply. Set the branch first.']
    problems = []
    if not PayrollSettings.objects.exists():
        problems.append('Payroll settings are not set up yet (Payroll Configuration).')
    if not StatutoryConfig.objects.filter(state_id=branch.state_id).exists():
        problems.append(f'No statutory rules (PT, ESI, LWF) are set up for {branch.state.name} in Payroll Configuration.')
    return problems


def _structure_for(employee: User, chosen):
    from apps.payroll.models import SalaryStructure
    from apps.payroll.services_salary_assignment import resolve_structure_for_employee

    return chosen or SalaryStructure.objects.filter(pk=resolve_structure_for_employee(employee)).first()


def salary_payload(plan: ConfirmationPlan) -> dict:
    """The new salary record, as Salary Setup would send it."""
    return {
        'annual_ctc': str(plan.annual_ctc), 'effective_from': plan.effective_date.isoformat(), 'reason': 'other', 'reason_note': SALARY_NOTE,
        'salary_structure': str(plan.structure.pk) if plan.structure else None,
    }


def _add_pay(plan: ConfirmationPlan, structure) -> list[str]:
    from apps.branch.models import Branch
    from apps.payroll.services_ctc_preview import PreviewRefused, preview_ctc
    from apps.payroll.services_salary_assignment import plan_salary_revision

    branch = Branch.objects.select_related('state').filter(branch_name=plan.employee.branch).first() if plan.employee.branch else None
    problems = _payroll_gaps(branch)
    plan.structure = _structure_for(plan.employee, structure)
    if plan.structure is None:
        return [*problems, 'There is no salary structure: choose one, or set a default structure in Payroll Configuration.']
    if not plan.structure.is_active:
        return [*problems, f'The salary structure "{plan.structure.name}" is switched off. Choose another one.']
    try:
        plan.breakup = preview_ctc(
            annual_ctc=plan.annual_ctc, structure=plan.structure, branch=branch, employee=plan.employee, as_of=plan.effective_date)
    except PreviewRefused as exc:
        return [*problems, str(exc)]
    problems += [issue['message'] for issue in plan.breakup['issues'] if issue.get('severity') == 'error']
    # Payroll keeps salaries for permanent employees only, which this person is from the effective date.
    as_permanent = copy.copy(plan.employee)
    as_permanent.employee_type = User.EMPLOYMENT_TYPE_PERMANENT
    revision = plan_salary_revision(as_permanent, salary_payload(plan))
    return problems + ([revision.error] if revision.error else [])


def kinds_for(internship: InternshipFacts | None) -> list[str]:
    return [KIND_LETTER, KIND_CERTIFICATE] if internship else [KIND_LETTER]


SWITCHED_OFF = {
    KIND_LETTER: 'The offer letter was switched off under Settings > Letters (PDF), so it is not sent.',
    KIND_CERTIFICATE: 'The internship certificate was switched off under Settings > Certificates, so it is not sent.',
}


def _add_documents(plan: ConfirmationPlan) -> None:
    """A document somebody switched off is left out and HR is told. It never stops the confirmation: once it is on again, Resend sends it."""
    switched_on = set(LetterTemplate.objects.filter(code__in=CODES.values(), is_active=True).values_list('code', flat=True))
    kinds = kinds_for(plan.internship)
    plan.documents = [kind for kind in kinds if CODES[kind] in switched_on]
    plan.notes = [SWITCHED_OFF[kind] for kind in kinds if kind not in plan.documents]
    if KIND_CERTIFICATE in plan.documents and plan.internship.end > timezone.localdate():
        plan.notes.append(f'The internship certificate names {format_date_display(plan.internship.end)} as the last day, which is still to come.')


def _id_problems(plan: ConfirmationPlan) -> list[str]:
    series = EmployeeCodeSeries.objects.filter(employment_type=User.EMPLOYMENT_TYPE_PERMANENT).first()
    if series is None:
        return ['The Permanent employee ID series is not set up (Settings > Employee Code).']
    plan.gets_new_id = not series.contains(plan.employee.employee_id)
    if plan.gets_new_id and series.is_exhausted:
        return ['The Permanent employee ID series has no numbers left. Widen it under Settings > Employee Code.']
    return []


def build_plan(employee: User, *, effective_date: date, annual_ctc: Decimal, structure=None, designation: str | None = None,
               internship_dates: tuple[date, date] | None = None) -> ConfirmationPlan:
    """`internship_dates` are the ones HR typed in; they are used only for an internship whose record has none."""
    plan = ConfirmationPlan(employee=employee, effective_date=effective_date, annual_ctc=annual_ctc)
    internship_problems = _add_internship(plan, internship_dates)
    plan.closes_internship = is_intern(employee) and not employee.internship_outcome and plan.internship is not None
    _add_documents(plan)
    plan.problems = [*_record_problems(plan, designation), *internship_problems, *_id_problems(plan), *_add_pay(plan, structure)]
    return plan
