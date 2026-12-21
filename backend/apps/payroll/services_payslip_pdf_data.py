"""What the payslip PDF shows, read from the payslip's stored (approved) record and the company's settings.

Every amount comes from a stored EmployeePayslip column or its stored component maps; nothing is recalculated. The only derived figures
are paid days (working days minus LOP days) and the employer-contribution total. The gratuity provision (an accrual, not pay) is not
printed.

The stored totals have two shapes. The payroll engine leaves one-off additions/arrears (adjustments_earning) out of gross_earnings and
adds them in net pay; the HR edit of reimbursements/bonus/LOP folds them into gross_earnings and leaves the salary-structure deductions
(other_deductions) out of total_deductions. So each of those two lines is listed only where the stored total says it was counted.
An adjustment counted in gross is an earnings line; one paid outside gross is not printed (a product decision), so on those payslips
the net pay is more than gross less deductions. The stored gross, total deductions and net pay are printed as they are. A record whose
lines still do not add up to its stored totals (the outside-gross adjustment included) is logged by id only (never an amount), and the
stored totals are still what the payslip shows.
"""
import logging
from dataclasses import dataclass
from decimal import Decimal

from apps.payroll.services_payroll_method import ATTENDANCE_NOT_APPLICABLE, is_attendance_based
from apps.payroll.services_payslip_pdf_format import (
    amount_in_words, format_date, format_day_count, format_days, format_long_date, mask_identifier, to_amount,
)
from apps.payroll.services_payslip_pdf_theme import DASH

logger = logging.getLogger(__name__)

# The largest gap between the printed lines and a stored total that rounding alone explains: each stored column is rounded to
# paise on its own, so a handful of lines can drift from their stored total by a few paise.
ROUNDING_TOLERANCE = Decimal('0.05')


@dataclass(frozen=True)
class Line:
    label: str
    amount: Decimal


@dataclass(frozen=True)
class YtdBlock:
    period_label: str
    fy_label: str
    range_label: str
    gross: Decimal
    deductions: Decimal
    income_tax: Decimal
    net: Decimal
    periods: int


@dataclass(frozen=True)
class PayslipDocument:
    month_label: str
    pay_date: str
    employee_name: str
    employee_code: str
    employee_fields: list
    attendance: list
    earnings: list
    deductions: list
    gross_earnings: Decimal
    total_deductions: Decimal
    net_pay: Decimal
    net_pay_in_words: str
    ytd: YtdBlock | None
    employer_lines: list
    employer_total: Decimal


def _text(value) -> str:
    return str(value or '').strip()


def _counted_in(stored_total: Decimal, lines_total: Decimal, extra: Decimal) -> bool:
    """Whether `extra` is part of `stored_total`: true when adding it brings the printed lines closer to the stored figure."""
    return bool(extra) and abs(stored_total - (lines_total + extra)) < abs(stored_total - lines_total)


def _component_lines(components: dict | None) -> list:
    return [Line(_text(name), to_amount(amount)) for name, amount in (components or {}).items() if to_amount(amount)]


def _bonus_lines(slip) -> list:
    """The typed bonus entries (Annual, Performance ...) when they add up to the stored bonus, otherwise the stored bonus as one line."""
    bonus = to_amount(slip.bonus)
    if not bonus:
        return []
    entries = [entry for entry in (slip.bonus_breakdown or []) if isinstance(entry, dict) and to_amount(entry.get('amount'))]
    if entries and sum(to_amount(entry.get('amount')) for entry in entries) == bonus:
        return [Line(f'Bonus – {_text(entry.get("type")) or "Other"}', to_amount(entry.get('amount'))) for entry in entries]
    return [Line('Bonus', bonus)]


def earnings_lines(slip) -> tuple[list, Decimal]:
    """(earning lines, adjustments paid outside gross). Zero lines are left out. The outside-gross figure is not printed; it is
    used only to check that the stored totals add up."""
    lines = [
        Line('Basic Salary', to_amount(slip.basic)),
        Line('House Rent Allowance', to_amount(slip.hra)),
        Line('Special Allowance', to_amount(slip.special_allowance)),
        *_component_lines(slip.other_earnings),
        *_bonus_lines(slip),
        Line('Reimbursements', to_amount(slip.reimbursements)),
    ]
    lines = [line for line in lines if line.amount]
    adjustments = to_amount(slip.adjustments_earning)
    if _counted_in(to_amount(slip.gross_earnings), sum((line.amount for line in lines), Decimal('0')), adjustments):
        return [*lines, Line('Adjustments & Arrears', adjustments)], Decimal('0')
    return lines, adjustments


def deduction_lines(slip) -> list:
    lop_days = format_days(slip.lop_days)
    lines = [
        Line(f'Loss of Pay ({lop_days} {"day" if lop_days == "1" else "days"})', to_amount(slip.lop_deduction)),
        Line('Provident Fund (PF)', to_amount(slip.pf_employee)),
        Line('Voluntary PF (VPF)', to_amount(slip.vpf_employee)),
        Line('Employee State Insurance (ESI)', to_amount(slip.esi_employee)),
        Line('Professional Tax', to_amount(slip.pt_deduction)),
        Line('Labour Welfare Fund (LWF)', to_amount(slip.lwf_employee)),
        Line('Income Tax (TDS)', to_amount(slip.income_tax)),
        Line('Other Deductions & Recoveries', to_amount(slip.adjustments_deduction)),
    ]
    lines = [line for line in lines if line.amount]
    structure_deductions = _component_lines(slip.other_deductions)
    structure_total = sum((line.amount for line in structure_deductions), Decimal('0'))
    if _counted_in(to_amount(slip.total_deductions), sum((line.amount for line in lines), Decimal('0')), structure_total):
        return [*lines, *structure_deductions]
    return lines


def _check_reconciles(slip, earnings: list, deductions: list, adjustments_outside_gross: Decimal):
    """Logs (by payslip id only) a stored record whose printed lines do not add up to its stored totals."""
    earned = sum((line.amount for line in earnings), Decimal('0'))
    deducted = sum((line.amount for line in deductions), Decimal('0'))
    gross, total_deductions, net = to_amount(slip.gross_earnings), to_amount(slip.total_deductions), to_amount(slip.net_pay)
    gaps = (earned - gross, deducted - total_deductions, gross + adjustments_outside_gross - total_deductions - net)
    if any(abs(gap) > ROUNDING_TOLERANCE for gap in gaps):
        logger.warning('Payslip %s: its component lines do not add up to its stored totals; the stored totals are printed.', slip.pk)


def _employee_fields(employee, profile, date_format: str) -> list:
    """(label, value) pairs for the details grid, in the approved order. The ten core details always show (a dash when one is not
    on record), so the grid keeps its shape; PAN and the ESI number are added only when on record. The bank account and PAN are
    masked to their last four characters; Aadhaar is never read."""
    def profile_value(name):
        return _text(getattr(profile, name, '')) if profile is not None else ''

    core = [
        ('Employee Name', _text(employee.full_name)),
        ('Employee ID', _text(employee.employee_id)),
        ('Designation', _text(employee.designation)),
        ('Department', _text(employee.department)),
        ('Work Location', _text(employee.work_location) or _text(employee.branch)),
        ('Date of Joining', format_date(employee.date_of_joining, date_format)),
        ('PF Number', profile_value('pf_number')),
        ('UAN', profile_value('uan_number')),
        ('Bank Name', profile_value('bank_name')),
        ('Account Number', mask_identifier(profile_value('account_number'))),
    ]
    optional = [
        ('PAN', mask_identifier(profile_value('pan_number'))),
        ('ESI Number', profile_value('esi_number')),
    ]
    return [(label, value or DASH) for label, value in core] + [(label, value) for label, value in optional if value]


def _attendance(slip, cycle) -> list:
    """The stored attendance, never recalculated: the pay month, working days for the cycle, LOP days, and paid days (working
    days less LOP days, as always). Day counts keep their fractions (20.50). The pay period (cycle dates) is not printed.
    A run without attendance (services_payroll_method) has no attendance: paid days and LOP days say Not Applicable."""
    working_days = Decimal(slip.total_working_days or 0)
    lop_days = Decimal(str(slip.lop_days or 0))
    has_attendance = is_attendance_based(cycle)
    return [
        ('Pay Month', cycle.cycle_start.strftime('%B %Y')),
        ('Working Days', format_days(working_days)),
        ('Paid Days', format_day_count(working_days - lop_days) if has_attendance else ATTENDANCE_NOT_APPLICABLE),
        ('Loss of Pay (LOP) Days', format_day_count(lop_days) if has_attendance else ATTENDANCE_NOT_APPLICABLE),
    ]


def _employer_lines(slip) -> list:
    # No gratuity provision line: it is an accrual (basic x gratuity rate), not pay, and is not shown on payslips.
    # A payslip from the payroll engine (calculation_version set) stored the employer PF split: EPF and EPS separately.
    pf_lines = [
        Line('Employer PF (EPF)', to_amount(slip.pf_epf_employer)),
        Line('Employer Pension (EPS)', to_amount(slip.pf_eps_employer)),
    ] if slip.calculation_version else [Line('Employer PF', to_amount(slip.pf_employer))]
    lines = [
        *pf_lines,
        Line('Employer ESI', to_amount(slip.esi_employer)),
        Line('Employer LWF', to_amount(slip.lwf_employer)),
    ]
    return [line for line in lines if line.amount]


def _ytd_block(ytd: dict | None) -> YtdBlock | None:
    if not ytd:
        return None
    return YtdBlock(
        period_label=ytd['period_label'], fy_label=ytd.get('fy_label', ''), range_label=ytd.get('range_label', ''),
        gross=to_amount(ytd['gross']), deductions=to_amount(ytd['total_deductions']), income_tax=to_amount(ytd['income_tax']),
        net=to_amount(ytd['net']), periods=int(ytd['periods']),
    )


def build_payslip_document(payslip, *, ytd: dict | None, date_format: str) -> PayslipDocument:
    """Everything the payslip page prints, from the stored record. `ytd` is payslip_ytd()'s result, or None to leave the
    year-to-date section out (it is never filled with this month's figures or zeros in place of missing data)."""
    employee, cycle = payslip.employee, payslip.cycle
    earnings, adjustments_outside_gross = earnings_lines(payslip)
    deductions = deduction_lines(payslip)
    _check_reconciles(payslip, earnings, deductions, adjustments_outside_gross)
    employer_lines = _employer_lines(payslip)
    return PayslipDocument(
        month_label=cycle.cycle_start.strftime('%B %Y'),
        pay_date=format_long_date(cycle.pay_date),
        employee_name=_text(employee.full_name),
        employee_code=_text(employee.employee_id),
        employee_fields=_employee_fields(employee, getattr(employee, 'profile', None), date_format),
        attendance=_attendance(payslip, cycle),
        earnings=earnings,
        deductions=deductions,
        gross_earnings=to_amount(payslip.gross_earnings),
        total_deductions=to_amount(payslip.total_deductions),
        net_pay=to_amount(payslip.net_pay),
        net_pay_in_words=amount_in_words(payslip.net_pay),
        ytd=_ytd_block(ytd),
        employer_lines=employer_lines,
        employer_total=sum((line.amount for line in employer_lines), Decimal('0')),
    )
