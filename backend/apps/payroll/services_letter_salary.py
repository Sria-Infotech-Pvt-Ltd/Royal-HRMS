"""The compensation table printed on appointment and offer letters: the employee's earnings, monthly and annual, from their pay structure."""
import logging
from decimal import Decimal

from apps.payroll.models_pay_component import PayComponent
from apps.payroll.services_compensation import ctc_breakup
from apps.payroll.services_payslip_pdf_format import format_inr

logger = logging.getLogger(__name__)

TOTAL_LABEL = 'Total Earnings'


def _money(value) -> str:
    return f'INR {format_inr(value, with_symbol=False)}'


def salary_rows_for_letter(employee, as_of_date) -> list[tuple[str, str, str]]:
    """[(label, monthly, annual)] for the earnings of the pay structure that applies to `employee` on `as_of_date`, ending with a total row.
    Returns [] when no compensation is set up for the person, so the letter prints without a table instead of failing."""
    try:
        breakup = ctc_breakup(employee, as_of_date)
    except Exception:  # noqa: BLE001 - a broken pay structure must not stop a letter; the table is left out and the cause is logged
        logger.warning('Compensation table for a letter could not be worked out for employee %s.', employee.employee_id, exc_info=True)
        return []
    if not breakup or 'monthly_breakdown' not in breakup:
        return []
    earnings = {c.code: c for c in PayComponent.objects.filter(code__in=breakup['monthly_breakdown'], category=PayComponent.CATEGORY_EARNING)}
    ordered = sorted(earnings.values(), key=lambda component: (component.display_order, component.code))
    rows, monthly_total = [], Decimal('0')
    for component in ordered:
        monthly = Decimal(breakup['monthly_breakdown'][component.code])
        if monthly == 0 and not component.show_if_zero:
            continue
        monthly_total += monthly
        rows.append((component.payslip_label or component.name, _money(monthly), _money(monthly * 12)))
    if not rows:
        return []
    rows.append((TOTAL_LABEL, _money(monthly_total), _money(monthly_total * 12)))
    return rows
