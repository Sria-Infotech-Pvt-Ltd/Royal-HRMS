"""What the payslip PDF shows, read from the payslip's stored (approved) record and the company's settings.

Every amount comes from a stored EmployeePayslip column or its stored component maps; nothing is recalculated. The only derived figures
are the ones the payslip has always shown: paid days (working days minus LOP days), the gratuity provision (basic x the configured
gratuity rate: an accrual, not pay) and the employer-contribution total.

The stored totals have two shapes. The payroll engine leaves one-off additions/arrears (adjustments_earning) out of gross_earnings and
adds them in net pay; the HR edit of reimbursements/bonus/LOP folds them into gross_earnings and leaves the salary-structure deductions
(other_deductions) out of total_deductions. So each of those two lines is placed where the stored total says it was counted, and the
stored gross, total deductions and net pay are printed as they are. A record whose lines still do not add up to its stored totals is
logged by id only (never an amount), and the stored totals are still what the payslip shows.
"""
import logging
from dataclasses import dataclass
from decimal import Decimal

from apps.payroll.services_payslip_pdf_format import (
    amount_in_words, format_date, format_days, mask_identifier, to_amount,
)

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
    adjustments_outside_gross: Decimal
    net_pay: Decimal
    net_pay_in_words: str
    ytd: YtdBlock | None
    employer_lines: list
    employer_total: Decimal
    has_gratuity: bool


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
    """(earning lines, adjustments shown outside gross). Zero lines are left out."""
    lines = [
        Line('Basic salary', to_amount(slip.basic)),
        Line('House rent allowance', to_amount(slip.hra)),
        Line('Special allowance', to_amount(slip.special_allowance)),
        *_component_lines(slip.other_earnings),
        *_bonus_lines(slip),
        Line('Reimbursements', to_amount(slip.reimbursements)),
    ]
    lines = [line for line in lines if line.amount]
    adjustments = to_amount(slip.adjustments_earning)
    if _counted_in(to_amount(slip.gross_earnings), sum((line.amount for line in lines), Decimal('0')), adjustments):
        return [*lines, Line('Adjustments and arrears', adjustments)], Decimal('0')
    return lines, adjustments


def deduction_lines(slip) -> list:
    lop_days = format_days(slip.lop_days)
    lines = [
        Line(f'Loss of pay ({lop_days} {"day" if lop_days == "1" else "days"})', to_amount(slip.lop_deduction)),
        Line('Provident fund (employee)', to_amount(slip.pf_employee)),
        Line('ESI (employee)', to_amount(slip.esi_employee)),
        Line('Professional tax', to_amount(slip.pt_deduction)),
        Line('Labour welfare fund (employee)', to_amount(slip.lwf_employee)),
        Line('Income tax (TDS)', to_amount(slip.income_tax)),
        Line('Other deductions and recoveries', to_amount(slip.adjustments_deduction)),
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
    """(label, value) pairs for the details grid. Name and ID always show; any other detail that is not on record is left out.
    The bank account and PAN are masked to their last four characters; Aadhaar is never read."""
    def profile_value(name):
        return _text(getattr(profile, name, '')) if profile is not None else ''

    fields = [
        ('Employee name', _text(employee.full_name) or '—'),
        ('Employee ID', _text(employee.employee_id) or '—'),
        ('Designation', _text(employee.designation)),
        ('Department', _text(employee.department)),
        ('Date of joining', format_date(employee.date_of_joining, date_format)),
        ('Work location', _text(employee.work_location) or _text(employee.branch)),
        ('Employment type', _text(getattr(employee, 'employee_type', ''))),
        ('Bank', profile_value('bank_name')),
        ('Account number', mask_identifier(profile_value('account_number'))),
        ('PAN', mask_identifier(profile_value('pan_number'))),
        ('UAN', profile_value('uan_number')),
        ('PF number', profile_value('pf_number')),
        ('ESI number', profile_value('esi_number')),
    ]
    return [(label, value) for label, value in fields if value]


def _attendance(slip, cycle, date_format: str) -> list:
    working_days = Decimal(slip.total_working_days or 0)
    lop_days = Decimal(str(slip.lop_days or 0))
    return [
        ('Pay period', f'{format_date(cycle.cycle_start, date_format)} – {format_date(cycle.cycle_end, date_format)}'),
        ('Working days', format_days(working_days)),
        ('Loss of pay (LOP) days', format_days(lop_days)),
        ('Paid days', format_days(working_days - lop_days)),
    ]


def _employer_lines(slip, gratuity_rate) -> tuple[list, bool]:
    gratuity = to_amount(Decimal(slip.basic or 0) * Decimal(gratuity_rate or 0) / 100)
    lines = [
        Line('Employer provident fund', to_amount(slip.pf_employer)),
        Line('Employer ESI', to_amount(slip.esi_employer)),
        Line('Employer labour welfare fund', to_amount(slip.lwf_employer)),
        Line('Gratuity provision (accrual)', gratuity),
    ]
    return [line for line in lines if line.amount], bool(gratuity)


def _ytd_block(ytd: dict | None) -> YtdBlock | None:
    if not ytd:
        return None
    return YtdBlock(
        period_label=ytd['period_label'], gross=to_amount(ytd['gross']), deductions=to_amount(ytd['total_deductions']),
        income_tax=to_amount(ytd['income_tax']), net=to_amount(ytd['net']), periods=int(ytd['periods']),
    )


def build_payslip_document(payslip, *, gratuity_rate, ytd: dict | None, date_format: str) -> PayslipDocument:
    """Everything the payslip page prints, from the stored record. `ytd` is payslip_ytd()'s result, or None to leave the
    year-to-date section out (it is never filled with this month's figures or zeros in place of missing data)."""
    employee, cycle = payslip.employee, payslip.cycle
    earnings, adjustments_outside_gross = earnings_lines(payslip)
    deductions = deduction_lines(payslip)
    _check_reconciles(payslip, earnings, deductions, adjustments_outside_gross)
    employer_lines, has_gratuity = _employer_lines(payslip, gratuity_rate)
    return PayslipDocument(
        month_label=cycle.cycle_start.strftime('%B %Y'),
        pay_date=format_date(cycle.pay_date, date_format),
        employee_name=_text(employee.full_name),
        employee_code=_text(employee.employee_id),
        employee_fields=_employee_fields(employee, getattr(employee, 'profile', None), date_format),
        attendance=_attendance(payslip, cycle, date_format),
        earnings=earnings,
        deductions=deductions,
        gross_earnings=to_amount(payslip.gross_earnings),
        total_deductions=to_amount(payslip.total_deductions),
        adjustments_outside_gross=adjustments_outside_gross,
        net_pay=to_amount(payslip.net_pay),
        net_pay_in_words=amount_in_words(payslip.net_pay),
        ytd=_ytd_block(ytd),
        employer_lines=employer_lines,
        employer_total=sum((line.amount for line in employer_lines), Decimal('0')),
        has_gratuity=has_gratuity,
    )
