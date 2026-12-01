"""
A sample shadow comparison on FICTIONAL demo data, printed to the console. Everything it creates (three fictional employees,
a live-style payroll cycle with payslips, assignments, new-engine slips) is rolled back at the end, so the database is left
exactly as it was.

    python manage.py payroll_shadow_demo

The three fictional people show the typical findings:
  FXD-001  full month                       -> new engine and live payroll agree
  FXD-002  joined on the 16th               -> agree (both prorate by days)
  FXD-003  two days of leave without pay    -> agree: both deduct loss of pay on the 26-day basis (Payroll Settings > Payment
                                               days divisor = fixed 26, which is how live payroll counts it).

Two settings make the two sides comparable: the divisor (fixed 26 here) and the components' rounding. Live payroll stores paise
(13846.15); a salary component rounds to the whole rupee unless its rounding is "No rounding", so the demo sets that on the
three prorated components. Without it the same run shows differences of under one rupee on FXD-003, inside the tolerance.
"""
from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.hrms.models import REQ_APPROVED, LeaveRequest
from apps.payroll.models import EmployeePayslip, PayrollCycle, PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure
from apps.payroll.services_shadow_compare import compare_cycle, shadow_run_cycle

D = Decimal
START, END = date(2099, 4, 1), date(2099, 4, 30)
# Live payslip figures as today's engine would store them (fictional). FXD-003 uses the 26-day LOP basis.
LIVE = {
    'FXD-001': dict(basic='15000', hra='6000', special_allowance='9000', pf_employee='1800', pt_deduction='200', gross_earnings='30000', total_deductions='2000', net_pay='28000'),
    'FXD-002': dict(basic='7500', hra='3000', special_allowance='4500', pf_employee='900', pt_deduction='200', gross_earnings='15000', total_deductions='1100', net_pay='13900'),
    'FXD-003': dict(basic='13846.15', hra='5538.46', special_allowance='8307.69', pf_employee='1662', pt_deduction='200', gross_earnings='27692.30', total_deductions='1862', net_pay='25830.30'),
}
ROUNDING_OFF = ('DEMO_BASIC', 'DEMO_HRA', 'DEMO_SPECIAL')
DEMO_MAP = {'basic': 'DEMO_BASIC', 'hra': 'DEMO_HRA', 'special_allowance': 'DEMO_SPECIAL', 'pf_employee': 'DEMO_PF',
            'pt_deduction': 'DEMO_PT', 'esi_employee': '', 'lwf_employee': '', 'income_tax': ''}


class Command(BaseCommand):
    help = 'Print a sample new-engine vs live payroll comparison on fictional data (nothing is kept).'

    def handle(self, *args, **options):
        with transaction.atomic():
            report = self._build()
            transaction.set_rollback(True)
        self._print(report)

    def _build(self):
        call_command('seed_payroll_setup_demo', verbosity=0)
        settings, _ = PayrollSettings.objects.get_or_create()
        settings.shadow_component_map, settings.payroll_based_on, settings.include_holidays_in_total_working_days = DEMO_MAP, 'leave', True
        settings.payment_days_divisor = PayrollSettings.DIVISOR_FIXED_26
        settings.save()
        PayComponent.objects.filter(code__in=ROUNDING_OFF).update(rounding_mode='none')       # rolled back with everything else
        admin = User.objects.create(email='fxd-admin@example.invalid', employee_id='FXD-ADMIN', full_name='Demo Admin')
        structure = PayStructure.objects.get(code='DEMO-STAFF')
        cycle = PayrollCycle.objects.create(cycle_start=START, cycle_end=END, pay_date=END, created_by=admin)
        for code, joined in (('FXD-001', date(2098, 1, 1)), ('FXD-002', date(2099, 4, 16)), ('FXD-003', date(2098, 1, 1))):
            person = User.objects.create(email=f'{code.lower()}@example.invalid', employee_id=code, full_name=f'Demo Person {code[-1]}', date_of_joining=joined)
            EmployeeCompensation.objects.create(employee=person, pay_structure=structure, annual_ctc=D('360000'), base=D('30000'),
                                                effective_from=min(joined, START), status='submitted', submitted_at=timezone.now())
            EmployeePayslip.objects.create(cycle=cycle, employee=person, annual_ctc=D('360000'), monthly_ctc=D('30000'),
                                           **{field: D(value) for field, value in LIVE[code].items()})
            if code == 'FXD-003':
                LeaveRequest.objects.create(employee=person, leave_type='LWP', start_date=date(2099, 4, 6), end_date=date(2099, 4, 7),
                                            total_days=D('2'), status=REQ_APPROVED, is_lwp=True)
        run = shadow_run_cycle(cycle, admin)
        return {'run': run, **compare_cycle(cycle)}

    def _print(self, report):
        out = self.stdout.write
        out(f"Shadow comparison, {report['period']['start']} to {report['period']['end']} (fictional demo data, rolled back)")
        out(f"New-engine slips made: {report['run']['created']}; errors: {report['run']['errors'] or 'none'}; tolerance: Rs {report['tolerance']}")
        out(f"{'EMPLOYEE':<9} {'COMPONENT':<17} {'LIVE':>11} {'NEW ENGINE':>11} {'DIFF':>9}  FLAG")
        for row in report['rows']:
            out(f"{row['employee_code']:<9} {row['component']:<17} {row['live']:>11} {row['new']:>11} {row['difference']:>9}  {'YES' if row['flagged'] else ''}")
        summary = report['summary']
        out(f"Summary: {summary['employees_compared']} employees compared, {summary['differences_flagged']} differences flagged "
            f"across {summary['employees_with_differences']} employee(s); without a new slip: {summary['without_new_slip'] or 'none'}")
