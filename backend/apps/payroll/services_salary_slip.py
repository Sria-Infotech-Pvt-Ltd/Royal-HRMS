"""
Salary slips (new engine): gather inputs, calculate with slip_engine, store, recalculate, submit, cancel.

Inputs, for one employee and one period:
  * segments: the submitted assignments that cover the period (two when the salary changed mid-period), each with its
    structure's rows in evaluation order and its own payment days;
  * days: services_slip_days (working days, payment days, LWP, absence);
  * employee fields for formulas: ONLY grade, designation, branch, department, date_of_joining, years_of_service
    (structure_rules.BASE_CONTEXT_NAMES) - never bank, identity, contact or personal fields;
  * submitted Additional Salary whose payroll date falls in the period.
Slips are shadow slips (see models_salary_slip). One live slip per employee per period: an overlapping slip is refused.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.payroll.models import PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_salary_slip import AdditionalSalary, SalarySlip, SalarySlipLine
from apps.payroll.services_salary_masters import (
    DEDUCTION_CATEGORIES, MastersError, audit, ordered_rows, row_condition, row_formula,
)
from apps.payroll.services_slip_tax import compute_tax_sheet
from apps.payroll.services_slip_days import HolidayIndex, build_day_book
from apps.payroll.slip_engine import AdditionalItem, ComponentSpec, Segment, SlipCalculationError, SlipInput, calculate

ZERO = Decimal('0')


@dataclass
class RunCache:
    """What every employee of one bulk run shares, loaded once instead of once per employee: the payroll settings, the period's
    holidays and each structure's rows. Passing it changes how many queries run, never the result."""

    settings: PayrollSettings
    holiday_index: HolidayIndex
    specs: dict = field(default_factory=dict)

    @classmethod
    def for_period(cls, start: date, end: date) -> 'RunCache':
        return cls(settings=payroll_settings(), holiday_index=HolidayIndex(start, end))

    def specs_for(self, structure) -> tuple:
        if structure.pk not in self.specs:
            self.specs[structure.pk] = structure_specs(structure)
        return self.specs[structure.pk]


def payroll_settings() -> PayrollSettings:
    return PayrollSettings.objects.first() or PayrollSettings()


def employee_fields(employee: User, on_date: date) -> dict:
    """The only employee facts a formula can read. Missing text is "", missing numbers are 0."""
    from core.access import current_seat
    seat = current_seat(employee)
    joined = employee.date_of_joining
    years = Decimal((on_date - joined).days) / Decimal('365.25') if joined and joined <= on_date else ZERO
    return {
        'grade': (seat.grade if seat else '') or '',
        'designation': employee.designation or '',
        'branch': employee.branch or '',
        'department': employee.department or '',
        'date_of_joining': joined.isoformat() if joined else '',
        'years_of_service': years.quantize(Decimal('0.01')),
    }


def structure_specs(structure) -> tuple:
    specs = []
    for row, component in ordered_rows(structure):
        if component is None:
            continue
        is_fixed = (row.calculation_method or component.calculation_method) == component.METHOD_FIXED and not row.formula
        specs.append(ComponentSpec(
            abbreviation=component.code, label=component.payslip_label or component.name,
            group='deduction' if component.category in DEDUCTION_CATEGORIES else 'earning',
            formula='' if is_fixed else row_formula(row, component), condition=row_condition(row, component),
            fixed_amount=row.value if row.value is not None else component.default_value,
            depends_on_payment_days=component.depends_on_payment_days, is_statistical=component.is_statistical,
            is_tax_component=component.variable_based_on_taxable_salary, is_taxable=component.is_taxable,
            rounding_mode=component.rounding_mode, rounding_step=component.rounding_step,
        ))
    return tuple(specs)


def assignments_for(employee: User, start: date, end: date) -> list:
    """(assignment, segment_start, segment_end) covering the period, in date order."""
    submitted = list(EmployeeCompensation.objects.filter(
        employee=employee, status=EmployeeCompensation.STATUS_SUBMITTED, effective_from__lte=end, pay_structure__isnull=False,
    ).select_related('pay_structure').order_by('effective_from', 'submitted_at', 'created_at'))
    starting = [a for a in submitted if a.effective_from <= start]
    chosen = ([starting[-1]] if starting else []) + [a for a in submitted if start < a.effective_from <= end]
    by_date = {}
    for assignment in chosen:          # two submitted on the same date: the later one wins
        by_date[max(assignment.effective_from, start)] = assignment
    dates = sorted(by_date)
    return [(by_date[day], day, (dates[i + 1] - timedelta(days=1)) if i + 1 < len(dates) else end) for i, day in enumerate(dates)]


def build_input(employee: User, start: date, end: date, settings: PayrollSettings | None = None, cache: RunCache | None = None) -> tuple:
    settings = settings or (cache.settings if cache else payroll_settings())
    pieces = assignments_for(employee, start, end)
    if not pieces:
        raise MastersError(f'{employee.employee_id}: no submitted salary structure assignment covers {start} to {end}.')
    book = build_day_book(employee, start, end, settings, cache.holiday_index if cache else None)
    specs_of = cache.specs_for if cache else structure_specs
    segments = tuple(Segment(start=s, end=e, base=a.base, variable=a.variable, payment_days=book.payment_days(s, e),
                             rows=specs_of(a.pay_structure), structure_code=a.pay_structure.code) for a, s, e in pieces)
    additional = tuple(
        AdditionalItem(item.component.code, item.component.payslip_label or item.component.name,
                       'deduction' if item.component.category in DEDUCTION_CATEGORIES else 'earning',
                       item.amount, item.overwrite_existing, item.component.is_statistical, item.component.is_taxable)
        for item in AdditionalSalary.objects.filter(employee=employee, status=AdditionalSalary.STATUS_SUBMITTED,
                                                    payroll_date__range=(start, end)).select_related('component')
    )
    slip_input = SlipInput(
        employee_code=employee.employee_id or str(employee.pk), total_working_days=book.total_working_days,
        employee_fields=employee_fields(employee, end), segments=segments, additional=additional,
        rounding=settings.formula_rounding, net_pay_rounding=settings.net_pay_rounding,
    )
    return slip_input, book, pieces


def _store(slip: SalarySlip, result, book, pieces, sheet=None) -> SalarySlip:
    lwp, absent = book.totals()
    last_assignment = pieces[-1][0]
    slip.structure, slip.assignment = last_assignment.pay_structure, last_assignment
    slip.segments = [{'start': s.isoformat(), 'end': e.isoformat(), 'structure': a.pay_structure.code,
                      'assignment': str(a.pk), 'payment_days': str(book.payment_days(s, e))} for a, s, e in pieces]
    slip.total_working_days, slip.payment_days = book.total_working_days, book.payment_days(slip.period_start, slip.period_end)
    slip.leave_without_pay, slip.absent_days = lwp, absent
    slip.gross_pay, slip.total_deduction, slip.net_pay = result.gross_pay, result.total_deduction, result.net_pay
    slip.rounded_total, slip.net_pay_in_words = result.rounded_total, result.net_pay_in_words
    slip.tax_sheet = sheet
    slip.save()
    slip.lines.all().delete()
    SalarySlipLine.objects.bulk_create([
        SalarySlipLine(slip=slip, component_code=line.abbreviation, label=line.label, group=line.group, amount=line.amount,
                       default_amount=line.default_amount, additional_amount=line.additional_amount,
                       is_statistical=line.is_statistical, order=index)
        for index, line in enumerate(result.lines)
    ])
    return slip


def _has_tax_component(slip_input) -> bool:
    return any(row.is_tax_component for segment in slip_input.segments for row in segment.rows)


def _calculated(employee, start, end, cache: RunCache | None = None):
    """(result, book, pieces, tax_sheet). A structure with an income tax component gets its tax from the projection (services_slip_tax):
    the slip is worked out once without tax to find the taxable pay, then again with this month's tax."""
    slip_input, book, pieces = build_input(employee, start, end, cache=cache)
    try:
        result = calculate(slip_input)
        sheet = None
        if _has_tax_component(slip_input):
            sheet = compute_tax_sheet(employee, start, end, result)
            result = calculate(replace(slip_input, tax_amount=Decimal(sheet['this_month_tax'])))
        return result, book, pieces, sheet
    except SlipCalculationError as exc:
        raise MastersError(exc.problems) from exc


@transaction.atomic
def create_slip(employee: User, start: date, end: date, user, posting_date: date | None = None, cache: RunCache | None = None) -> SalarySlip:
    """A draft slip for the period. Re-running for the same period recalculates that draft; any other live slip that overlaps
    the period (draft or submitted) is refused."""
    User.objects.select_for_update().filter(pk=employee.pk).first()          # one slip creation per employee at a time
    overlapping = SalarySlip.objects.filter(employee=employee, period_start__lte=end, period_end__gte=start).exclude(status=SalarySlip.STATUS_CANCELLED)
    same = overlapping.filter(period_start=start, period_end=end, status=SalarySlip.STATUS_DRAFT).first()
    if overlapping.exclude(pk=getattr(same, 'pk', None)).exists():
        clash = overlapping.exclude(pk=getattr(same, 'pk', None)).first()
        raise MastersError(f'{employee.employee_id} already has a {clash.get_status_display().lower()} slip for {clash.period_start} to {clash.period_end}.')
    result, book, pieces, sheet = _calculated(employee, start, end, cache)
    slip = same or SalarySlip(employee=employee, period_start=start, period_end=end, created_by=user)
    slip.posting_date = posting_date or end
    slip = _store(slip, result, book, pieces, sheet)
    audit(user, 'salary_slip_created' if same is None else 'salary_slip_recalculated', slip,
          {'employee_id': employee.employee_id, 'period': f'{start}..{end}'})
    return slip


@transaction.atomic
def recalculate_slip(slip: SalarySlip, user) -> SalarySlip:
    if slip.status != SalarySlip.STATUS_DRAFT:
        raise MastersError('Only a draft slip can be recalculated.')
    result, book, pieces, sheet = _calculated(slip.employee, slip.period_start, slip.period_end)
    slip = _store(slip, result, book, pieces, sheet)
    audit(user, 'salary_slip_recalculated', slip, {'employee_id': slip.employee.employee_id})
    return slip


def submit_slip(slip: SalarySlip, user) -> SalarySlip:
    if slip.status != SalarySlip.STATUS_DRAFT:
        raise MastersError('Only a draft slip can be submitted.')
    slip.status, slip.submitted_by, slip.submitted_at = SalarySlip.STATUS_SUBMITTED, user, timezone.now()
    slip.save(update_fields=['status', 'submitted_by', 'submitted_at', 'updated_at'])
    audit(user, 'salary_slip_submitted', slip, {'employee_id': slip.employee.employee_id})
    return slip


def cancel_slip(slip: SalarySlip, user) -> SalarySlip:
    if slip.status not in (SalarySlip.STATUS_DRAFT, SalarySlip.STATUS_SUBMITTED, SalarySlip.STATUS_WITHHELD):
        raise MastersError('This slip is already cancelled.')
    slip.status, slip.cancelled_by, slip.cancelled_at = SalarySlip.STATUS_CANCELLED, user, timezone.now()
    slip.save(update_fields=['status', 'cancelled_by', 'cancelled_at', 'updated_at'])
    audit(user, 'salary_slip_cancelled', slip, {'employee_id': slip.employee.employee_id})
    return slip
