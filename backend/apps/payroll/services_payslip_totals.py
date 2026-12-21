"""Payslip totals after a manual line is added to a calculated payslip (reimbursements, bonus, a manual unpaid-days
correction), with the same definitions the calculation engine uses (services_payroll_engine):

    gross earnings   = basic + HRA + special allowance + other earnings + reimbursements + bonus
    total deductions = unpaid days + employee PF + VPF + employee ESI + PT + employee LWF + TDS + structure deductions
                       + one-time deductions
    net pay          = gross earnings + one-time additions - total deductions
Employer contributions never enter these totals."""
from decimal import Decimal

ZERO = Decimal('0')


def _sum(values) -> Decimal:
    return sum((Decimal(str(value)) for value in (values or {}).values()), ZERO)


def recompute_totals(payslip) -> list[str]:
    """Sets gross_earnings, total_deductions and net_pay on `payslip`; returns the changed field names."""
    payslip.gross_earnings = (
        payslip.basic + payslip.hra + payslip.special_allowance + _sum(payslip.other_earnings)
        + payslip.reimbursements + payslip.bonus
    )
    payslip.total_deductions = (
        payslip.lop_deduction + payslip.pf_employee + payslip.vpf_employee + payslip.esi_employee
        + payslip.pt_deduction + payslip.lwf_employee + payslip.income_tax + _sum(payslip.other_deductions)
        + payslip.adjustments_deduction
    )
    payslip.net_pay = payslip.gross_earnings + payslip.adjustments_earning - payslip.total_deductions
    return ['gross_earnings', 'total_deductions', 'net_pay']


_TOTAL_FIELDS = {
    'monthly_ctc': 'monthly_ctc', 'basic': 'basic', 'hra': 'hra', 'gross_earnings': 'gross_earnings',
    'employee_deductions': 'total_deductions', 'employer_contributions': 'employer_contributions_total',
    'net_pay': 'net_pay',
}


def cycle_totals(cycle) -> dict:
    """Whole-cycle totals for the Earnings & Deductions cards, summed by the database over every payslip of the cycle
    (the list itself is paginated)."""
    from django.db.models import Count, Sum

    aggregates = cycle.payslips.aggregate(
        payslip_count=Count('id'), **{key: Sum(field) for key, field in _TOTAL_FIELDS.items()},
    )
    totals = {key: str(aggregates[key] or ZERO) for key in _TOTAL_FIELDS}
    totals['payslip_count'] = aggregates['payslip_count']
    totals['outdated_count'] = cycle.payslips.filter(is_outdated=True).count()
    return totals
