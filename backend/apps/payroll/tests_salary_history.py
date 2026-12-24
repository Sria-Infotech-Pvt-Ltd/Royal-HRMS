"""Effective-dated salary history: historical records, scheduled hikes, month-by-month payroll, mid-month changes, the
impact preview, recomputing drafts and arrears for released payroll. Synthetic data only (testing_ctc_fixtures)."""
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import AuditLog
from apps.payroll.engine.legacy import process_payroll_cycle
from apps.payroll.models import (
    ArrearsLine, ArrearsRequest, BranchPayrollConfig, EmployeePayslip, EmployeeSalaryConfig, PayrollAdjustment,
    PayrollCycle, StatutoryConfig,
)
from apps.payroll.services_payroll_readiness import ctc_in_force
from apps.payroll.services_salary_timeline import end_dates, timelines
from apps.payroll.testing_ctc_fixtures import CtcFixture

D = Decimal
day = datetime.date
SIX_LAKH, SEVEN_TWENTY = D('600000'), D('720000')      # 50,000 and 60,000 a month


class SalaryHistoryCase(CtcFixture):
    def setUp(self):
        super().setUp()
        self.first = self.employee.salary_configs.get()

    def month(self, year, month, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED, branch=None):
        start = day(year, month, 1)
        end = day(year + month // 12, month % 12 + 1, 1) - datetime.timedelta(days=1)
        return self._cycle(status=status, start=start, end=end, branch=branch)

    def run_month(self, year, month, final_status=None):
        cycle = self.month(year, month)
        process_payroll_cycle(cycle)
        if final_status:
            PayrollCycle.objects.filter(pk=cycle.pk).update(status=final_status)
            EmployeePayslip.objects.filter(cycle=cycle).update(status=EmployeePayslip.STATUS_PAID)
            cycle.refresh_from_db()
        return cycle

    def payload(self, ctc, effective_from, **extra):
        return {'employee': str(self.employee.pk), 'annual_ctc': str(ctc), 'effective_from': effective_from.isoformat(),
                **extra}

    def save(self, ctc, effective_from, client=None, **extra):
        return (client or self.client).post(
            reverse('employee-salary-list'), self.payload(ctc, effective_from, **extra), format='json')

    def impact(self, ctc, effective_from, client=None, **extra):
        return (client or self.client).post(
            reverse('employee-salary-impact'), self.payload(ctc, effective_from, **extra), format='json')

    def historical(self, ctc, effective_from, **extra):
        return self.save(ctc, effective_from, historical_correction=True, reason_note='Entered late', **extra)

    def slip(self, cycle):
        return EmployeePayslip.objects.get(cycle=cycle, employee=self.employee)

    def periods(self):
        records = timelines([self.employee.pk])[self.employee.pk]
        ends = end_dates(records)
        return [(record.effective_from, ends[record.pk], record.annual_ctc) for record in records]


class TimelineTests(SalaryHistoryCase):
    def test_a_record_before_the_existing_one_leaves_it_unchanged(self):      # scenario 1, with the figures of the request
        EmployeeSalaryConfig.objects.filter(pk=self.first.pk).update(annual_ctc=D('300000'), effective_from=day(2026, 8, 1))
        before = EmployeeSalaryConfig.objects.values().get(pk=self.first.pk)
        refused = self.save('180000', day(2025, 7, 1))
        self.assertEqual(refused.status_code, 400)
        self.assertTrue(refused.data['data']['requires_historical'])
        response = self.historical('180000', day(2025, 7, 1))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(EmployeeSalaryConfig.objects.values().get(pk=self.first.pk), before)
        self.assertEqual(self.periods(), [
            (day(2025, 7, 1), day(2026, 7, 31), D('180000')), (day(2026, 8, 1), None, D('300000'))])
        added = EmployeeSalaryConfig.objects.get(annual_ctc=D('180000'))
        self.assertEqual((added.is_active, added.is_historical_correction, added.created_by), (False, True, self.admin))

    def test_a_future_hike_keeps_the_present_salary_in_force_until_it_starts(self):      # scenario 2
        self.assertEqual(self.save(SEVEN_TWENTY, day(2027, 4, 1)).status_code, 201)
        self.assertEqual(ctc_in_force([self.employee.pk], day(2027, 3, 31)), {self.employee.pk: SIX_LAKH})
        self.assertEqual(ctc_in_force([self.employee.pk], day(2027, 4, 1)), {self.employee.pk: SEVEN_TWENTY})
        row = next(row for row in self.client.get(reverse('salary-setup-list'), {'search': 'FX0001'}).data['data']['results'])
        self.assertEqual((row['salary']['annual_ctc'], row['upcoming_salary']['annual_ctc'], row['state']),
                         ('600000.00', '720000.00', 'configured'))

    def test_a_record_between_two_others_splits_the_period(self):      # scenario 3
        self.save(SEVEN_TWENTY, day(2026, 10, 1))
        self.assertEqual(self.historical('660000', day(2026, 4, 1)).status_code, 201)
        self.assertEqual(self.periods(), [
            (day(2025, 1, 1), day(2026, 3, 31), SIX_LAKH), (day(2026, 4, 1), day(2026, 9, 30), D('660000')),
            (day(2026, 10, 1), None, SEVEN_TWENTY)])
        self.assertEqual(EmployeeSalaryConfig.objects.get(employee=self.employee, is_active=True).annual_ctc, SEVEN_TWENTY)

    def test_two_records_cannot_start_on_the_same_day(self):      # scenario 8
        response = self.historical('500000', day(2025, 1, 1))
        self.assertEqual(response.status_code, 400)
        self.assertIn('already starts on', response.data['message'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            EmployeeSalaryConfig.objects.create(employee=self.employee, annual_ctc=D('1'), effective_from=day(2025, 1, 1))
        self.assertEqual(self.employee.salary_configs.count(), 1)

    def test_saving_over_the_current_start_date_keeps_the_replaced_record_as_history(self):      # scenario 8
        self.assertEqual(self.save('630000', day(2025, 1, 1)).status_code, 201)
        self.first.refresh_from_db()
        self.assertEqual((self.first.annual_ctc, self.first.is_superseded), (SIX_LAKH, True))
        self.assertEqual(self.periods(), [(day(2025, 1, 1), None, D('630000'))])
        rows = self.client.get(reverse('employee-salary-history', args=[self.employee.pk])).data['data']
        self.assertEqual(sorted(row['state'] for row in rows), ['current', 'replaced'])

    def test_a_historical_correction_needs_a_reason_and_a_date_after_joining(self):
        self.save(SEVEN_TWENTY, day(2026, 10, 1))
        self.assertEqual(self.save('660000', day(2026, 4, 1), historical_correction=True).status_code, 400)
        early = self.historical('400000', day(2024, 6, 1))
        self.assertIn('joined on', early.data['message'])

    def test_history_shows_dates_author_and_breakdown(self):
        self.save(SEVEN_TWENTY, day(2026, 10, 1), reason='increment')
        rows = self.client.get(reverse('employee-salary-history', args=[self.employee.pk])).data['data']
        self.assertEqual([(row['effective_from'], row['effective_to']) for row in rows],
                         [('2026-10-01', None), ('2025-01-01', '2026-09-30')])
        self.assertEqual(rows[0]['created_by_name'], self.admin.full_name)
        breakdown = self.client.get(reverse('employee-salary-breakdown', args=[rows[1]['id']])).data['data']
        self.assertEqual(D(str(breakdown['summary']['gross_monthly'])), D('50000'))
        own = APIClient()
        own.force_authenticate(user=self.employee)
        self.assertIsNone(own.get(reverse('employee-salary-history', args=[self.employee.pk])).data['data'][0]['created_by_name'])
        self.assertEqual(own.get(reverse('employee-salary-breakdown', args=[rows[1]['id']])).status_code, 200)


class RetroactivePayrollTests(SalaryHistoryCase):
    def test_april_to_december_pays_each_month_on_its_own_salary(self):      # scenario 4
        self.assertEqual(self.save(SEVEN_TWENTY, day(2026, 10, 1)).status_code, 201)
        gross = [self.slip(self.run_month(2026, month)).gross_earnings for month in range(4, 13)]
        self.assertEqual(gross, [D('50000')] * 6 + [D('60000')] * 3)

    def test_a_change_inside_the_month_is_paid_by_calendar_days(self):
        self.save(SEVEN_TWENTY, day(2026, 11, 16))
        slip = self.slip(self.run_month(2026, 11))
        # 15 of 30 days on 50,000 and 15 on 60,000.
        self.assertFields(slip, {'gross_earnings': D('55000'), 'basic': D('22000'), 'hra': D('8800'),
                                 'special_allowance': D('24200'), 'annual_ctc': SEVEN_TWENTY, 'pf_employee': D('3000')})
        rows = slip.calculation_details['salary_segments']
        self.assertEqual([(row['from'], row['to'], row['days'], row['gross']) for row in rows], [
            ('2026-11-01', '2026-11-15', 15, '25000.00'), ('2026-11-16', '2026-11-30', 15, '30000.00')])
        self.assertEqual(slip.net_pay, slip.gross_earnings - slip.total_deductions)

    def test_a_joiner_whose_salary_changes_in_the_same_month(self):
        self.employee.date_of_joining = day(2026, 11, 11)
        self.employee.save(update_fields=['date_of_joining'])
        self.save(SEVEN_TWENTY, day(2026, 11, 21))
        # Employed 20 of 30 days: 10 on 50,000 and 10 on 60,000.
        self.assertEqual(self.slip(self.run_month(2026, 11)).gross_earnings, D('36666.67'))

    def test_only_the_periods_of_the_new_salary_become_outdated(self):
        september, october = self.run_month(2026, 9), self.run_month(2026, 10)
        self.save(SEVEN_TWENTY, day(2026, 10, 1))
        self.assertEqual((self.slip(september).is_outdated, self.slip(october).is_outdated), (False, True))


class ImpactTests(SalaryHistoryCase):
    def test_an_unreleased_payroll_is_previewed_and_recomputed(self):      # scenario 5
        self.save(SEVEN_TWENTY, day(2026, 12, 1))
        cycle = self.run_month(2026, 10)
        original = self.slip(cycle)
        preview = self.impact('660000', day(2026, 10, 1), historical_correction=True).data['data']
        self.assertEqual((preview['affected_from'], preview['affected_to']), ('2026-10-01', '2026-11-30'))
        [period] = preview['periods']
        self.assertEqual((period['state'], period['can_recompute'], period['difference']['gross_earnings']),
                         ('draft', True, '5000.00'))
        self.assertEqual(self.slip(cycle).net_pay, original.net_pay)      # a preview stores nothing
        self.assertEqual(self.employee.salary_configs.count(), 2)
        response = self.historical('660000', day(2026, 10, 1), recompute_cycles=[str(cycle.pk)])
        self.assertEqual(response.data['data']['recomputed'], ['Oct 2026'])
        recomputed = self.slip(cycle)
        self.assertEqual((recomputed.pk, recomputed.gross_earnings, recomputed.is_outdated), (original.pk, D('55000'), False))
        self.assertEqual(str(recomputed.net_pay), period['revised']['net_pay'])
        self.assertEqual(EmployeePayslip.objects.filter(cycle=cycle, employee=self.employee).count(), 1)

    def test_an_unreleased_payroll_that_is_not_chosen_stays_outdated(self):
        cycle = self.run_month(2026, 10)
        response = self.save(SEVEN_TWENTY, day(2026, 10, 1))
        self.assertTrue(self.slip(cycle).is_outdated)
        self.assertIn('Recompute Oct 2026 before releasing it.', response.data['message'])

    def test_arrears_added_to_a_calculated_draft_ask_for_it_to_be_recomputed(self):
        october, _ = self.paid_october()
        november = self.run_month(2026, 11)
        periods = self.impact(SEVEN_TWENTY, day(2026, 10, 1), historical_correction=True).data['data']['periods']
        response = self.pay_arrears(october, periods[0]['arrears_amount'])
        self.assertEqual(response.data['data']['still_outdated'], ['Nov 2026'])
        self.assertTrue(self.slip(november).is_outdated)
        # Recomputing it is what puts the arrears on the payslip.
        self.assertEqual(PayrollAdjustment.objects.get().month, day(2026, 11, 1))
        process_payroll_cycle(november)
        self.assertEqual(self.slip(november).adjustments_earning, D(periods[0]['arrears_amount']))

    def paid_october(self):
        cycle = self.run_month(2026, 10, final_status=PayrollCycle.STATUS_PAID)
        return cycle, EmployeePayslip.objects.values().get(cycle=cycle, employee=self.employee)

    def pay_arrears(self, cycle, total, **extra):
        return self.historical(SEVEN_TWENTY, day(2026, 10, 1), arrears_cycles=[str(cycle.pk)],
                               expected_arrears_total=total, arrears_month='2026-11-01', **extra)

    def test_a_paid_payroll_is_settled_by_arrears_in_the_next_one(self):      # scenario 6
        cycle, original = self.paid_october()
        self.assertTrue(self.save(SEVEN_TWENTY, day(2026, 10, 1)).data['data']['requires_historical'])
        [period] = self.impact(SEVEN_TWENTY, day(2026, 10, 1), historical_correction=True).data['data']['periods']
        self.assertEqual((period['state'], period['can_recompute'], period['difference']['gross_earnings']),
                         ('released', False, '10000.00'))
        response = self.pay_arrears(cycle, period['arrears_amount'])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(EmployeePayslip.objects.values().get(pk=original['id']), original)      # the paid payslip is untouched
        adjustment = PayrollAdjustment.objects.get(employee=self.employee)
        self.assertEqual((adjustment.type, adjustment.month, str(adjustment.amount)),
                         (PayrollAdjustment.ARREAR, day(2026, 11, 1), period['arrears_amount']))
        self.assertEqual(ArrearsRequest.objects.get().adjustment, adjustment)
        self.assertEqual(ArrearsLine.objects.get(component_code='GROSS_EARNINGS').difference, D('10000'))
        november = self.slip(self.run_month(2026, 11))
        self.assertFields(november, {'gross_earnings': D('60000'), 'adjustments_earning': adjustment.amount})
        log = AuditLog.objects.get(action='salary_historical_correction')
        self.assertEqual((log.user, log.changes['arrears_periods']), (self.admin, ['2026-10-01']))

    def test_the_same_arrears_cannot_be_added_twice(self):
        cycle, _ = self.paid_october()
        [period] = self.impact(SEVEN_TWENTY, day(2026, 10, 1), historical_correction=True).data['data']['periods']
        self.pay_arrears(cycle, period['arrears_amount'])
        again = self.pay_arrears(cycle, period['arrears_amount'])
        self.assertTrue(again.data['data']['unchanged'])
        self.assertEqual(PayrollAdjustment.objects.count(), 1)

    def test_nothing_is_saved_when_the_arrears_differ_from_the_preview(self):
        cycle, _ = self.paid_october()
        self.assertEqual(self.pay_arrears(cycle, '1.00').status_code, 409)
        self.assertEqual((self.employee.salary_configs.count(), PayrollAdjustment.objects.count()), (1, 0))

    def test_arrears_cannot_go_into_a_released_month(self):
        cycle, _ = self.paid_october()
        [period] = self.impact(SEVEN_TWENTY, day(2026, 10, 1), historical_correction=True).data['data']['periods']
        response = self.historical(SEVEN_TWENTY, day(2026, 10, 1), arrears_cycles=[str(cycle.pk)],
                                   expected_arrears_total=period['arrears_amount'], arrears_month='2026-10-01')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PayrollAdjustment.objects.count(), 0)

    def test_a_released_payroll_can_never_be_chosen_for_recomputing(self):
        cycle, original = self.paid_october()
        response = self.historical(SEVEN_TWENTY, day(2026, 10, 1), recompute_cycles=[str(cycle.pk)])
        self.assertEqual(response.status_code, 409)
        self.assertEqual(EmployeePayslip.objects.values().get(pk=original['id']), original)

    def test_a_lower_salary_is_recovered_as_a_deduction(self):
        cycle, _ = self.paid_october()
        [period] = self.impact('540000', day(2026, 10, 1), historical_correction=True).data['data']['periods']
        self.historical('540000', day(2026, 10, 1), arrears_cycles=[str(cycle.pk)], arrears_month='2026-11-01',
                        expected_arrears_total=period['arrears_amount'])
        adjustment = PayrollAdjustment.objects.get()
        self.assertEqual((adjustment.type, -adjustment.amount), (PayrollAdjustment.DEDUCTION, D(period['arrears_amount'])))

    def test_the_amounts_of_a_salary_already_paid_on_are_not_edited(self):
        self.paid_october()
        response = self.client.put(reverse('employee-salary-detail', args=[self.first.pk]), {'annual_ctc': '900000'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.first.refresh_from_db()
        self.assertEqual(self.first.annual_ctc, SIX_LAKH)

    def test_who_may_do_it(self):
        other_branch = APIClient()
        self.payroll_a.branch = self.branch_b.branch_name
        self.payroll_a.save(update_fields=['branch'])
        other_branch.force_authenticate(user=self.payroll_a)
        self.assertEqual(self.impact(SEVEN_TWENTY, day(2026, 10, 1), client=other_branch).status_code, 403)
        own = APIClient()
        own.force_authenticate(user=self.employee)
        self.assertEqual(self.impact(SEVEN_TWENTY, day(2026, 10, 1), client=own).status_code, 403)
        self.employee.is_superuser = True      # even an administrator, for their own past salary
        self.employee.save(update_fields=['is_superuser'])
        response = self.save(SEVEN_TWENTY, day(2025, 6, 1), client=own, historical_correction=True, reason_note='Mine')
        self.assertEqual(response.status_code, 403)


class EsiOnlyTests(SalaryHistoryCase):
    def test_fifteen_thousand_a_month_with_esi_and_no_pf(self):      # scenario 7
        StatutoryConfig.objects.update(esi_applicable=True)
        BranchPayrollConfig.objects.create(branch=self.branch_a, pf_applicability='exempt')
        self.save('180000', day(2025, 1, 1))
        slip = self.slip(self.run_month(2026, 11))
        # Basic 6,000, HRA 2,400, Special 6,600. ESI wages leave HRA out: 12,600.
        # 0.75% = 94.50 -> 95; 3.25% = 409.50 -> 410 (rounded up).
        self.assertFields(slip, {'gross_earnings': D('15000'), 'pf_employee': D('0'), 'pf_employer': D('0'),
                                 'esi_employee': D('95'), 'esi_employer': D('410')})
        self.assertEqual(slip.net_pay, D('15000') - D('95') - slip.pt_deduction)
