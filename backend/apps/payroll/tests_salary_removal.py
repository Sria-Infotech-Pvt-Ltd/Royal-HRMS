"""Deleting a past salary entered by mistake: a historical correction or an ordinary salary that has ended
(services_salary_removal). Synthetic data only."""
import datetime

from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import AuditLog
from apps.payroll.engine.legacy import process_payroll_cycle
from apps.payroll.models import ArrearsRequest, EmployeePayslip, EmployeeSalaryConfig, PayrollAdjustment, PayrollCycle
from apps.payroll.tests_salary_history import SEVEN_TWENTY, SalaryHistoryCase

day = datetime.date
DELETED = 'past_salary_deleted'


class SalaryRemovalTests(SalaryHistoryCase):
    """The employee has 6,00,000 from 1 Jan 2025; the mistake is 7,20,000 from 1 Oct 2026."""

    def add_mistake(self, **extra):
        response = self.historical(SEVEN_TWENTY, day(2026, 10, 1), **extra)
        self.assertEqual(response.status_code, 201, response.data)
        return EmployeeSalaryConfig.objects.get(pk=response.data['data']['id'])

    def delete(self, record, client=None):
        return (client or self.client).delete(reverse('employee-salary-detail', args=[record.pk]))

    def history(self, client=None):
        response = (client or self.client).get(reverse('employee-salary-history', args=[self.employee.pk]))
        return {row['id']: row for row in response.data['data']}

    def assertKept(self, record, response, text, status=400):
        self.assertEqual(response.status_code, status, response.data)
        self.assertIn(text, response.data['message'])
        self.assertTrue(EmployeeSalaryConfig.objects.filter(pk=record.pk).exists())
        self.assertFalse(AuditLog.objects.filter(action=DELETED).exists())

    def test_the_period_goes_back_to_the_salary_before_it_and_the_audit_log_keeps_the_values(self):
        original = EmployeeSalaryConfig.objects.values().get(pk=self.first.pk)
        mistake = self.add_mistake()
        self.assertFalse(EmployeeSalaryConfig.objects.get(pk=self.first.pk).is_active)
        response = self.delete(mistake)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn('Past salary deleted: 01 Oct 2026', response.data['message'])
        self.assertEqual(self.periods(), [(day(2025, 1, 1), None, 600000)])
        self.assertEqual(EmployeeSalaryConfig.objects.values().get(pk=self.first.pk), original)   # the latest record again
        log = AuditLog.objects.get(action=DELETED)
        self.assertEqual((log.user, log.object_id), (self.admin, str(self.employee.pk)))
        self.assertEqual((log.changes['annual_ctc'], log.changes['effective_from'], log.changes['note']),
                         ('720000.00', '2026-10-01', 'Entered late'))
        self.assertEqual(self.slip(self.run_month(2026, 10)).gross_earnings, 50000)

    def test_the_salary_in_force_a_scheduled_and_a_replaced_one_stay(self):
        self.save('630000', day(2025, 1, 1))                      # replaces the first one
        self.save(SEVEN_TWENTY, day(2099, 1, 1))                  # not started yet
        rows = self.history()
        self.assertEqual(sorted((row['state'], row['can_delete']) for row in rows.values()),
                         [('current', False), ('replaced', False), ('scheduled', False)])
        for pk in rows:
            record = EmployeeSalaryConfig.objects.get(pk=pk)
            self.assertKept(record, self.delete(record), 'Only a previous salary or a historical correction can be deleted')

    def test_a_previous_salary_can_be_deleted_and_the_one_before_it_covers_its_dates(self):
        self.save('660000', day(2026, 4, 1))
        self.save(SEVEN_TWENTY, day(2026, 10, 1))
        previous = EmployeeSalaryConfig.objects.get(annual_ctc=660000)
        row = self.history()[str(previous.pk)]
        self.assertEqual((row['state'], row['can_delete'], row['delete_leaves_no_salary']), ('past', True, False))
        response = self.delete(previous)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['message'], 'Past salary deleted: 01 Apr 2026 to 30 Sep 2026.')
        self.assertEqual(self.periods(), [(day(2025, 1, 1), day(2026, 9, 30), 600000), (day(2026, 10, 1), None, 720000)])
        self.assertEqual(self.employee.salary_configs.get(is_active=True).annual_ctc, 720000)
        self.assertFalse(AuditLog.objects.get(action=DELETED).changes['was_historical_correction'])

    def test_deleting_the_first_salary_leaves_no_salary_for_its_dates_and_says_so(self):
        self.save('630000', day(2025, 1, 1))                      # replaces the first one, which does not come back
        self.save(SEVEN_TWENTY, day(2026, 10, 1))
        previous = EmployeeSalaryConfig.objects.get(annual_ctc=630000)
        september = self.run_month(2026, 9)
        self.assertTrue(self.history()[str(previous.pk)]['delete_leaves_no_salary'])
        response = self.delete(previous)
        self.assertIn('The first salary now starts on 01 Oct 2026. Recompute Sep 2026', response.data['message'])
        self.assertEqual(self.periods(), [(day(2026, 10, 1), None, 720000)])
        self.first.refresh_from_db()
        self.assertTrue(self.first.is_superseded)
        process_payroll_cycle(september)                          # nothing to pay the month on: its draft goes
        self.assertFalse(EmployeePayslip.objects.filter(cycle=september, employee=self.employee).exists())

    def test_a_previous_salary_that_released_payroll_was_paid_on_stays(self):
        self.save('600000', day(2026, 4, 1), annual_variable_pay='60000')   # the same CTC as before, paid differently
        self.run_month(2026, 9, final_status=PayrollCycle.STATUS_PAID)
        self.save(SEVEN_TWENTY, day(2026, 10, 1))
        previous = EmployeeSalaryConfig.objects.get(effective_from=day(2026, 4, 1))
        self.assertKept(previous, self.delete(previous), 'Payroll for Sep 2026 was released on this salary')
        self.assertEqual(self.delete(self.first).status_code, 200)     # no released month was paid on this one

    def test_the_current_salary_stays(self):
        self.assertKept(self.first, self.delete(self.first), 'Only a previous salary or a historical correction can be deleted')

    def test_the_only_salary_of_an_employee_stays(self):
        EmployeeSalaryConfig.objects.filter(pk=self.first.pk).update(is_historical_correction=True)
        self.assertFalse(self.history()[str(self.first.pk)]['can_delete'])
        self.assertKept(self.first, self.delete(self.first), 'only salary of this employee')

    def test_only_unreleased_drafts_of_its_period_must_be_recomputed(self):
        september = self.run_month(2026, 9)
        mistake = self.add_mistake()
        october = self.run_month(2026, 10)
        self.assertEqual(self.slip(october).gross_earnings, 60000)
        response = self.delete(mistake)
        self.assertEqual(response.data['data']['months_to_recompute'], ['Oct 2026'])
        self.assertIn('Recompute Oct 2026 before releasing it.', response.data['message'])
        self.assertEqual((self.slip(september).is_outdated, self.slip(october).is_outdated), (False, True))

    def test_a_salary_that_released_payroll_was_paid_on_stays(self):
        mistake = self.add_mistake()
        self.run_month(2026, 10, final_status=PayrollCycle.STATUS_PAID)
        self.assertKept(mistake, self.delete(mistake), 'Payroll for Oct 2026 was released on this salary')

    def test_payroll_released_before_the_mistake_does_not_stop_the_deletion(self):
        cycle = self.run_month(2026, 10, final_status=PayrollCycle.STATUS_PAID)
        before = EmployeePayslip.objects.values().get(cycle=cycle)
        self.assertEqual(self.delete(self.add_mistake()).status_code, 200)
        self.assertEqual(EmployeePayslip.objects.values().get(cycle=cycle), before)

    def test_a_salary_released_payroll_paid_part_of_a_month_on_stays(self):
        response = self.historical(SEVEN_TWENTY, day(2026, 10, 16))
        self.run_month(2026, 10, final_status=PayrollCycle.STATUS_PAID)
        mistake = EmployeeSalaryConfig.objects.get(pk=response.data['data']['id'])
        self.assertKept(mistake, self.delete(mistake), 'Payroll for Oct 2026 was released on this salary')

    def add_mistake_with_arrears(self):
        cycle = self.run_month(2026, 10, final_status=PayrollCycle.STATUS_PAID)
        [period] = self.impact(SEVEN_TWENTY, day(2026, 10, 1), historical_correction=True).data['data']['periods']
        return cycle, self.add_mistake(arrears_cycles=[str(cycle.pk)], arrears_month='2026-11-01',
                                       expected_arrears_total=period['arrears_amount'])

    def test_arrears_not_paid_yet_are_removed_with_it(self):
        cycle, mistake = self.add_mistake_with_arrears()
        before = EmployeePayslip.objects.values().get(cycle=cycle)
        amount = str(PayrollAdjustment.objects.get().amount)
        november = self.run_month(2026, 11)
        response = self.delete(mistake)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn('Its arrears were removed from November 2026 payroll.', response.data['message'])
        self.assertEqual((PayrollAdjustment.objects.count(), ArrearsRequest.objects.count()), (0, 0))
        self.assertTrue(self.slip(november).is_outdated)
        self.assertEqual(EmployeePayslip.objects.values().get(cycle=cycle), before)
        [removed] = AuditLog.objects.get(action=DELETED).changes['arrears_removed']
        self.assertEqual((removed['month'], removed['amount']), ('2026-11-01', amount))

    def test_a_salary_whose_arrears_were_paid_stays(self):
        _, mistake = self.add_mistake_with_arrears()
        # A later revision, so November itself is not paid on the mistake: only its arrears are.
        self.save('780000', day(2026, 11, 1))
        self.run_month(2026, 11, final_status=PayrollCycle.STATUS_PAID)
        self.assertKept(mistake, self.delete(mistake), 'arrears of this salary were paid in November 2026')
        self.assertEqual((PayrollAdjustment.objects.count(), ArrearsRequest.objects.count()), (1, 1))

    def test_a_replaced_correction_can_be_deleted_without_touching_payroll(self):
        replaced = self.add_mistake()
        right = self.historical('660000', day(2026, 10, 1)).data['data']['id']
        october = self.run_month(2026, 10)
        self.assertEqual(self.delete(replaced).status_code, 200)
        self.assertFalse(self.slip(october).is_outdated)
        self.assertEqual(str(self.employee.salary_configs.get(is_active=True).pk), right)

    def test_deleting_a_correction_brings_back_the_one_it_had_replaced(self):
        right = EmployeeSalaryConfig.objects.get(pk=self.historical('660000', day(2026, 10, 1)).data['data']['id'])
        response = self.delete(self.add_mistake())
        self.assertIn('The earlier correction for the same date is used again.', response.data['message'])
        self.assertEqual(self.periods(), [(day(2025, 1, 1), day(2026, 9, 30), 600000), (day(2026, 10, 1), None, 660000)])
        self.assertEqual(self.employee.salary_configs.get(is_active=True), right)
        self.assertEqual(AuditLog.objects.get(action=DELETED).changes['used_again'], str(right.pk))
        self.assertEqual(self.delete(right).status_code, 200)       # and that one can be deleted as well
        self.assertEqual(self.periods(), [(day(2025, 1, 1), None, 600000)])

    def test_a_correction_an_ordinary_revision_had_replaced_does_not_come_back(self):
        self.historical('660000', day(2026, 10, 1))
        self.assertEqual(self.save('780000', day(2026, 10, 1)).status_code, 201)
        EmployeeSalaryConfig.objects.filter(annual_ctc=780000).update(effective_from=day(2026, 9, 1))
        self.assertEqual(self.delete(self.add_mistake()).status_code, 200)
        self.assertEqual(self.periods(), [(day(2025, 1, 1), day(2026, 8, 31), 600000), (day(2026, 9, 1), None, 780000)])

    def test_a_replaced_correction_that_released_payroll_was_paid_on_stays(self):
        mistake = self.add_mistake()
        self.run_month(2026, 10, final_status=PayrollCycle.STATUS_PAID)
        self.assertEqual(self.historical('660000', day(2026, 10, 1)).status_code, 201)
        self.assertKept(mistake, self.delete(mistake), 'Payroll for Oct 2026 was released on this salary')

    def test_who_may_do_it(self):
        mistake = self.add_mistake()
        own_branch, signed_out, employee = APIClient(), APIClient(), APIClient()
        own_branch.force_authenticate(self.payroll_a)
        employee.force_authenticate(self.employee)
        self.assertFalse(self.history(employee)[str(mistake.pk)]['can_delete'])
        self.assertKept(mistake, self.delete(mistake, employee), 'Only HR admin', status=403)
        self.assertIn(self.delete(mistake, signed_out).status_code, (401, 403))
        self.employee.__class__.objects.filter(pk=self.employee.pk).update(branch=self.branch_b.branch_name)
        self.assertKept(mistake, self.delete(mistake, own_branch), 'Access denied', status=403)
        self.employee.__class__.objects.filter(pk=self.employee.pk).update(branch=self.branch_a.branch_name)
        self.assertEqual(self.delete(mistake, own_branch).status_code, 200)
        self.assertEqual(self.delete(mistake).status_code, 404)

    def test_nobody_deletes_from_their_own_salary_history(self):
        mistake = self.add_mistake()
        EmployeeSalaryConfig.objects.filter(employee=self.employee).update(employee=self.payroll_a)
        client = APIClient()
        client.force_authenticate(self.payroll_a)
        rows = client.get(reverse('employee-salary-history', args=[self.payroll_a.pk])).data['data']
        self.assertFalse(any(row['can_delete'] for row in rows))
        self.assertKept(mistake, self.delete(mistake, client), 'your own salary history', status=403)
