"""
Payroll does not depend on attendance (services_payroll_method).

Every new run is calculated from Salary Setup alone: no attendance sign-off, no attendance status read, no loss of pay of any kind
(absence, half day, late mark, incomplete or missing records, approved unpaid leave). Salary structure, proration for joining or an
approved last working day, PF, ESI, PT, LWF, TDS, adjustments, reimbursements and bonuses are unchanged. Historical runs calculated
with attendance keep their stored figures; an unfinished one loses its old loss of pay when it is calculated again.
"""
from __future__ import annotations

import datetime
import importlib
import io
import re
from decimal import Decimal

from django.apps import apps as django_apps
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.attendance.models import AttendanceRecord
from apps.branch.models import Branch, City, State
from apps.hrms.models import REQ_APPROVED, LeaveRequest
from apps.notifications.models import Notification
from apps.payroll.engine.legacy import _proration_end, _run_payroll_processing
from apps.payroll.models import (
    EmployeePayslip, EmployeeSalaryConfig, ManagerAttendanceApproval, PayrollAdjustment, PayrollCycle, PayrollSettings,
    SalaryComponent, SalaryStructure, StatutoryConfig,
)
from apps.payroll.services_income_tax import estimate_monthly_tds
from apps.payroll.services_payslip_pdf import payslip_pdf_file

START, END, PAY = datetime.date(2026, 11, 1), datetime.date(2026, 11, 30), datetime.date(2026, 12, 5)
WITHOUT = PayrollCycle.METHOD_WITHOUT_ATTENDANCE
ATTENDANCE = PayrollCycle.METHOD_ATTENDANCE_BASED
# Every field attendance used to move. Equal across employees with the same salary setup, whatever their attendance.
PAY_FIELDS = (
    'gross_earnings', 'total_working_days', 'lop_days', 'lop_deduction', 'pf_wage_base', 'pf_employee', 'pf_employer',
    'esi_employee', 'esi_employer', 'pt_deduction', 'lwf_employee', 'lwf_employer', 'income_tax', 'total_deductions', 'net_pay',
)


class AttendanceFreeBase(TestCase):
    def setUp(self):
        call_command('seed_statutory_schemes')
        call_command('seed_tax_year_config')
        SalaryStructure.objects.update(is_default=False)
        self.structure = SalaryStructure.objects.create(name='Attendance-free structure', is_default=True)
        SalaryComponent.objects.create(
            structure=self.structure, name='Basic', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_BALANCE_CTC, value=Decimal('0'), order=0,   # all the CTC left for earnings
        )
        state = State.objects.create(name='Attendance Free State', code='AF')
        StatutoryConfig.objects.create(
            state=state, pt_applicable=True, pt_slabs=[{'min': 0, 'max': None, 'amount': 200}],
            esi_applicable=True, esi_wage_ceiling=Decimal('21000'),
            esi_employee_rate=Decimal('0.75'), esi_employer_rate=Decimal('3.25'),
            lwf_applicable=True, lwf_employee_amount=Decimal('20'), lwf_employer_amount=Decimal('40'),
            lwf_frequency=StatutoryConfig.LWF_MONTHLY,
        )
        self.branch = Branch.objects.create(
            branch_code='AFB01', branch_name='Attendance Free Branch', address='Test Address', state=state,
            city=City.objects.create(name='Attendance Free City', state=state),
            latitude=Decimal('17.4'), longitude=Decimal('78.4'), allowed_radius_meters=150,
        )
        self.hr = make_user('af-hr@example.com', role=make_role(
            'af_hr', permission_codenames=['payroll.view', 'payroll.create', 'payroll.edit', 'settings.edit'],
        ), employee_id='AFHR01', is_superuser=True)
        self.employee = self._employee('AF0001')
        self.client = APIClient()
        self.client.force_authenticate(user=self.hr)

    def _employee(self, code, joined=datetime.date(2025, 1, 1)) -> User:
        employee = make_user(f'{code.lower()}@example.com', role=make_role(f'af_role_{code}'), employee_id=code,
                             onboarding_status=User.ONBOARDING_COMPLETE, date_of_joining=joined,
                             branch=self.branch.branch_name)
        EmployeeSalaryConfig.objects.create(employee=employee, salary_structure=self.structure,
                                            annual_ctc=Decimal('240000'), effective_from=datetime.date(2025, 1, 1))
        return employee

    def _cycle(self, method=WITHOUT, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED) -> PayrollCycle:
        return PayrollCycle.objects.create(cycle_start=START, cycle_end=END, pay_date=PAY, created_by=self.hr,
                                           status=status, payroll_method=method, branch=self.branch)

    def _attendance(self, employee, statuses):
        """One record per day from the cycle start, in order."""
        for offset, status in enumerate(statuses):
            AttendanceRecord.objects.create(employee=employee, date=START + datetime.timedelta(days=offset), status=status)

    def _payslip(self, cycle, employee=None) -> EmployeePayslip:
        return EmployeePayslip.objects.get(cycle=cycle, employee=employee or self.employee)


class CalculationTests(AttendanceFreeBase):
    def test_with_no_attendance_at_all_the_configured_salary_and_statutory_deductions_are_paid(self):
        cycle = self._cycle()
        result = _run_payroll_processing(cycle)

        self.assertEqual(result['created_count'], 1)
        self.assertFalse(AttendanceRecord.objects.exists())   # nothing artificial was created
        slip = self._payslip(cycle)
        # CTC 20,000/month, Nov 2026 (PF ceiling 25,000); employer PF, ESI, gratuity inside CTC: 20,000-1,999-542-801.
        self.assertEqual(slip.gross_earnings, Decimal('16658'))
        self.assertEqual((slip.lop_days, slip.lop_deduction), (Decimal('0'), Decimal('0')))
        self.assertEqual(slip.total_working_days, 26)   # the configured working days (Payroll Rules default)
        # Employee deductions: PF 12% of 16,658, ESI 0.75% rounded up (gross under 21,000), PT slab, monthly LWF, TDS.
        self.assertEqual((slip.pf_wage_base, slip.pf_employee), (Decimal('16658'), Decimal('1999')))
        self.assertEqual(slip.esi_employee, Decimal('125'))
        self.assertEqual((slip.pt_deduction, slip.lwf_employee), (Decimal('200'), Decimal('20')))
        self.assertEqual(slip.income_tax, estimate_monthly_tds(Decimal('16658'), 'new', None))
        # Employer contributions stay separate from the employee's deductions and never reduce net pay.
        self.assertEqual((slip.pf_employer, slip.esi_employer, slip.lwf_employer), (Decimal('1999'), Decimal('542'), Decimal('40')))
        self.assertEqual(slip.gratuity_provision, Decimal('801'))
        self.assertEqual(slip.total_deductions, Decimal('1999') + Decimal('125') + Decimal('200') + Decimal('20') + slip.income_tax)
        self.assertEqual(slip.net_pay, slip.gross_earnings - slip.total_deductions)

    def test_identical_salary_setups_are_paid_identically_whatever_the_attendance(self):
        present, absent, mixed = self._employee('AF0002'), self._employee('AF0003'), self._employee('AF0004')
        self._attendance(present, [AttendanceRecord.STATUS_PRESENT] * 26)
        self._attendance(absent, [AttendanceRecord.STATUS_ABSENT] * 26)   # zero attendance
        self._attendance(mixed, [
            AttendanceRecord.STATUS_ABSENT, AttendanceRecord.STATUS_HALF_DAY, AttendanceRecord.STATUS_LATE,
            AttendanceRecord.STATUS_LATE, AttendanceRecord.STATUS_LATE, AttendanceRecord.STATUS_INCOMPLETE,
        ] + [AttendanceRecord.STATUS_PRESENT] * 10)   # absences, a half day, late marks, a missing clock-out, missing days
        LeaveRequest.objects.create(
            employee=mixed, leave_type='lwp', duration='full_day', start_date=datetime.date(2026, 11, 20),
            end_date=datetime.date(2026, 11, 21), total_days=Decimal('2'), lop_days=Decimal('0'), reason='Test',
            status=REQ_APPROVED, is_lwp=True,
        )
        cycle = self._cycle()
        _run_payroll_processing(cycle)

        reference = self._payslip(cycle)   # self.employee: no attendance records at all
        for employee in (present, absent, mixed):
            slip = self._payslip(cycle, employee)
            for field in PAY_FIELDS:
                self.assertEqual(getattr(slip, field), getattr(reference, field), f'{employee.employee_id} {field}')

    def test_non_attendance_inputs_still_change_pay(self):
        PayrollAdjustment.objects.create(employee=self.employee, month=START, type=PayrollAdjustment.DEDUCTION,
                                         amount=Decimal('500'), label='Salary advance recovery', created_by=self.hr)
        PayrollAdjustment.objects.create(employee=self.employee, month=START, type=PayrollAdjustment.ADDITION,
                                         amount=Decimal('1000'), label='Approved incentive', created_by=self.hr)
        joiner = self._employee('AF0005', joined=datetime.date(2026, 11, 16))
        cycle = self._cycle()
        _run_payroll_processing(cycle)

        slip = self._payslip(cycle)
        self.assertEqual((slip.adjustments_deduction, slip.adjustments_earning), (Decimal('500'), Decimal('1000')))
        self.assertEqual(slip.net_pay, slip.gross_earnings + Decimal('1000') - slip.total_deductions)
        self.assertEqual(round(self._payslip(cycle, joiner).gross_earnings, 2), Decimal('8329.00'))   # 15/30 of 16,658

    def test_an_approved_last_working_day_is_the_termination_date_even_after_the_last_attendance(self):
        leaver = User(is_active=False)
        last_attendance = [datetime.date(2026, 11, 3), datetime.date(2026, 11, 10)]
        cycle = PayrollCycle(cycle_start=START, cycle_end=END)
        self.assertEqual(
            _proration_end(leaver, cycle, START, last_working_day=datetime.date(2026, 11, 20), attendance_dates=last_attendance),
            datetime.date(2026, 11, 20),
        )
        # With no approved last working day, the last attendance date is the only end date on record, as before.
        self.assertEqual(_proration_end(leaver, cycle, START, attendance_dates=last_attendance), datetime.date(2026, 11, 10))


class WorkflowTests(AttendanceFreeBase):
    def test_run_payroll_creates_a_run_ready_to_calculate_with_no_attendance_signoff(self):
        make_user('af-manager@example.com', role=make_role('af_manager', can_manage_team=True), employee_id='AFMG01',
                  branch=self.branch.branch_name)
        response = self.client.post(reverse('payroll-cycle-list'), {
            'cycle_start': str(START), 'cycle_end': str(END), 'pay_date': str(PAY), 'branch_id': str(self.branch.pk),
            'payroll_method': ATTENDANCE,   # an old client's choice is ignored: there is no method to choose
        }, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        cycle = PayrollCycle.objects.get(pk=response.data['data']['id'])
        self.assertEqual((cycle.status, cycle.payroll_method), (PayrollCycle.STATUS_ATTENDANCE_APPROVED, WITHOUT))
        self.assertFalse(ManagerAttendanceApproval.objects.filter(cycle=cycle).exists())
        sent = list(Notification.objects.values_list('title', 'message'))
        self.assertFalse(any('attendance' in f'{title} {message}'.lower() for title, message in sent), sent)   # no sign-off ask
        self.assertEqual(AuditLog.objects.get(action='payroll_cycle_created').changes['payroll_method'], WITHOUT)
        signoff = self.client.post(reverse('payroll-approve-attendance', args=[cycle.pk]), {'level': 'L2'}, format='json')
        self.assertEqual(signoff.status_code, 409, signoff.data)

    def test_select_all_and_continue_never_reads_or_verifies_attendance(self):
        self._employee('AF0006')
        self._attendance(self.employee, [AttendanceRecord.STATUS_INCOMPLETE, AttendanceRecord.STATUS_ABSENT])
        cycle = self._cycle()
        table = AttendanceRecord._meta.db_table

        with CaptureQueriesContext(connection) as queries:
            listed = self.client.get(reverse('payroll-cycle-eligible-employees', args=[cycle.pk]))
            codes = [row['employee_id'] for row in listed.data['data']['results']]   # Select All
            processed = self.client.post(reverse('payroll-process', args=[cycle.pk]), {'employee_ids': codes}, format='json')

        self.assertEqual(processed.status_code, 200, processed.data)
        self.assertEqual(sorted(codes), ['AF0001', 'AF0006'])
        self.assertEqual(processed.data['data']['payslip_count'], 2)
        self.assertEqual(self._payslip(cycle).lop_days, Decimal('0'))
        for query in queries.captured_queries:
            sql = query['sql']
            self.assertNotIn(f'"{table}"."status"', sql)   # no attendance status is ever read
            # The only mention is the unchanged eligibility rule for deactivated leavers, inside the employee query.
            self.assertNotIn(f'FROM "{table}"', sql.split(' WHERE ', 1)[0], sql)

    def test_loss_of_pay_cannot_be_entered_on_a_payslip(self):
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        slip = self._payslip(cycle)
        refused = self.client.patch(reverse('payslip-reimb-bonus', args=[slip.pk]), {'lop_days': '2'}, format='json')
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual(self._payslip(cycle).lop_days, Decimal('0'))
        cleared = self.client.patch(reverse('payslip-reimb-bonus', args=[slip.pk]), {'lop_days': '0'}, format='json')
        self.assertEqual(cleared.status_code, 200, cleared.data)

    def test_reimbursements_and_bonuses_still_add_to_pay(self):
        settings_row = PayrollSettings.objects.first() or PayrollSettings.objects.create()
        settings_row.enable_reimbursements, settings_row.enable_bonuses = True, True
        settings_row.save()
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        before = self._payslip(cycle)
        response = self.client.patch(reverse('payslip-reimb-bonus', args=[before.pk]),
                                     {'reimbursements': '1200', 'bonus': '800'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        after = self._payslip(cycle)
        self.assertEqual(after.gross_earnings, before.gross_earnings + Decimal('2000'))
        self.assertEqual(after.net_pay, before.net_pay + Decimal('2000'))
        self.assertEqual(after.lop_deduction, Decimal('0'))

    def test_the_payslip_pdf_has_no_loss_of_pay_line(self):
        self._attendance(self.employee, [AttendanceRecord.STATUS_ABSENT] * 5)
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        _filename, pdf = payslip_pdf_file(self._payslip(cycle))
        self.assertTrue(pdf.startswith(b'%PDF'))
        text = ' '.join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
        self.assertIn('AF0001', text)
        self.assertIsNone(re.search(r'Loss of pay \(\d', text, re.IGNORECASE))   # no LOP deduction line


class HistoryTests(AttendanceFreeBase):
    def _legacy_run(self, status, lop_days=Decimal('3')) -> PayrollCycle:
        """A run calculated with attendance before this change: its payslip carries attendance loss of pay."""
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        lop_deduction = Decimal('20000') / 26 * lop_days
        EmployeePayslip.objects.filter(cycle=cycle).update(
            lop_days=lop_days, lop_deduction=lop_deduction,
            total_deductions=self._payslip(cycle).total_deductions + lop_deduction,
            net_pay=self._payslip(cycle).net_pay - lop_deduction,
        )
        PayrollCycle.objects.filter(pk=cycle.pk).update(payroll_method=ATTENDANCE, status=status)
        cycle.refresh_from_db()
        return cycle

    def test_recalculating_an_unfinished_attendance_based_run_removes_its_old_loss_of_pay(self):
        cycle = self._legacy_run(PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        for attempt in range(2):   # a second recalculation must not bring anything back either
            response = self.client.post(reverse('payroll-process', args=[cycle.pk]), {}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            slip = self._payslip(cycle)
            self.assertEqual((slip.lop_days, slip.lop_deduction), (Decimal('0'), Decimal('0')), attempt)
            self.assertEqual(slip.net_pay, slip.gross_earnings - slip.total_deductions)
        cycle.refresh_from_db()
        self.assertEqual(cycle.payroll_method, WITHOUT)
        removed = [log.changes['stale_payslips_removed'] for log in AuditLog.objects.filter(action='payroll_cycle_processed')]
        self.assertEqual(sorted(removed), [0, 1])

    def test_paid_history_is_never_recalculated_or_changed(self):
        cycle = self._legacy_run(PayrollCycle.STATUS_PAID)
        stored = {field: getattr(self._payslip(cycle), field) for field in PAY_FIELDS}

        response = self.client.post(reverse('payroll-process', args=[cycle.pk]), {}, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        cycle.refresh_from_db()
        self.assertEqual((cycle.status, cycle.payroll_method), (PayrollCycle.STATUS_PAID, ATTENDANCE))
        self.assertEqual({field: getattr(self._payslip(cycle), field) for field in PAY_FIELDS}, stored)
        self.assertEqual(stored['lop_days'], Decimal('3'))

    def test_the_migration_releases_runs_waiting_for_attendance_signoff_and_audits_it(self):
        waiting = self._cycle(ATTENDANCE, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        paid = self._legacy_run(PayrollCycle.STATUS_PAID)
        PayrollCycle.objects.filter(pk=paid.pk).update(cycle_start=datetime.date(2026, 10, 1), cycle_end=datetime.date(2026, 10, 31))
        migration = importlib.import_module('apps.payroll.migrations.0051_payroll_without_attendance')

        migration.release_runs_waiting_for_attendance(django_apps, None)

        waiting.refresh_from_db()
        paid.refresh_from_db()
        self.assertEqual((waiting.status, waiting.payroll_method), (PayrollCycle.STATUS_ATTENDANCE_APPROVED, ATTENDANCE))
        self.assertEqual((paid.status, paid.payroll_method), (PayrollCycle.STATUS_PAID, ATTENDANCE))
        log = AuditLog.objects.get(action='payroll_attendance_signoff_released')
        self.assertEqual((log.object_id, log.changes['from']), (str(waiting.pk), PayrollCycle.STATUS_ATTENDANCE_PENDING))
