"""
Payroll adjustments: the payroll-run lock (services_payroll_days.lock_reason) on add,
delete and bulk import, and the audit trail (payroll_adjustment_added / _removed).

A month's adjustments are read by the payroll runs starting in that month (company-wide,
or the employee's branch; cancelled runs ignored). Once such a run is past calculation,
has payslips sent to employees or has a salary transfer, its adjustments can't change.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.branch.models import Branch, City
from apps.payroll import services_adjustment_import as adj_imp
from apps.payroll.models import EmployeePayslip, PayrollAdjustment, PayrollCycle, SalaryTransferBatch
from apps.payroll.tests_adjustment_import import Fixture
from apps.payroll.tests_salary_components import _login

LIST = '/api/payroll/adjustments/'
JAN = datetime.date(2026, 1, 1)
EDITABLE = (PayrollCycle.STATUS_DRAFT, PayrollCycle.STATUS_ATTENDANCE_PENDING,
            PayrollCycle.STATUS_ATTENDANCE_APPROVED, PayrollCycle.STATUS_PAYSLIPS_GENERATED)
LOCKED = (PayrollCycle.STATUS_PROCESSING, PayrollCycle.STATUS_QUERY_WINDOW_OPEN,
          PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED)
TYPES = (PayrollAdjustment.ADDITION, PayrollAdjustment.DEDUCTION, PayrollAdjustment.ARREAR)


class Base(Fixture):
    def add(self, type_='addition', amount='1500', client=None, code='SCA', month='2026-01'):
        body = {'employee_code': code, 'month': month, 'type': type_, 'label': 'Travel', 'amount': amount}
        return (client or self.api).post(LIST, body, format='json')

    def delete(self, adjustment, client=None):
        return (client or self.api).delete(f'{LIST}{adjustment.pk}/')

    def saved(self, type_='addition', employee=None, month=JAN):
        return PayrollAdjustment.objects.create(employee=employee or self.emp_a, month=month, type=type_,
                                                label='Saved', amount=Decimal('700'))

    def audits(self, action):
        return list(AuditLog.objects.filter(action=action).order_by('created_at'))


class DraftRunTests(Base):
    def test_editable_runs_allow_every_type(self):
        for status in EDITABLE:
            PayrollCycle.objects.all().delete()
            self.cycle(1, status=status)
            for type_ in TYPES:
                resp = self.add(type_)
                self.assertEqual(resp.status_code, 201, (status, type_, resp.data))
                adj = PayrollAdjustment.objects.get(pk=resp.data['data']['id'])
                self.assertEqual(self.delete(adj).status_code, 200, (status, type_))

    def test_no_run_cancelled_run_other_month_or_other_branch_do_not_block(self):
        self.cycle(1, status=PayrollCycle.STATUS_CANCELLED)
        self.cycle(2, status=PayrollCycle.STATUS_PAID)                          # February run
        other = Branch.objects.create(branch_code='LKO', branch_name='LockOther', status=Branch.STATUS_ACTIVE,
                                      state=self.state, city=City.objects.first())
        branch_run = self.cycle(1, status=PayrollCycle.STATUS_PAID)
        branch_run.branch = other
        branch_run.save(update_fields=['branch'])
        self.assertEqual(self.add().status_code, 201)
        self.assertEqual(self.delete(self.saved()).status_code, 200)


class LockedRunTests(Base):
    def assert_blocked(self, why):
        adj = self.saved()
        before = PayrollAdjustment.objects.count()
        resp = self.add()
        self.assertEqual(resp.status_code, 400, why)
        self.assertIn('adjustments can no longer be added for this month', resp.data['message'], why)
        resp = self.delete(adj)
        self.assertEqual(resp.status_code, 400, why)
        self.assertIn('adjustments can no longer be deleted for this month', resp.data['message'], why)
        self.assertEqual(PayrollAdjustment.objects.count(), before, why)
        self.assertTrue(PayrollAdjustment.objects.filter(pk=adj.pk).exists(), why)
        self.assertFalse(AuditLog.objects.filter(action__in=['payroll_adjustment_added',
                                                             'payroll_adjustment_removed']).exists(), why)
        adj.delete()

    def test_company_wide_run_past_calculation(self):
        for status in LOCKED:
            PayrollCycle.objects.all().delete()
            self.cycle(1, status=status)
            self.assert_blocked(status)

    def test_own_branch_run_past_calculation(self):
        run = self.cycle(1, status=PayrollCycle.STATUS_PAID)
        run.branch = self.branch
        run.save(update_fields=['branch'])
        self.assert_blocked('branch run paid')

    def test_payslips_sent_to_employees(self):
        run = self.cycle(1, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        EmployeePayslip.objects.create(cycle=run, employee=self.emp_b, status=EmployeePayslip.STATUS_SENT,
                                       annual_ctc=Decimal('360000'), monthly_ctc=Decimal('30000'))
        self.assert_blocked('payslips sent')
        self.assertIn('Payslips have been sent to employees; adjustments can no longer be changed.',
                      self.add().data['message'])

    def test_salary_transfer_exists(self):
        run = self.cycle(1, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        SalaryTransferBatch.objects.create(cycle=run)
        self.assert_blocked('transfer')

    def test_finalised_payslip_is_unchanged_by_a_refused_delete(self):
        run = self.cycle(1, status=PayrollCycle.STATUS_PAID)
        slip = EmployeePayslip.objects.create(cycle=run, employee=self.emp_a, status=EmployeePayslip.STATUS_SENT,
                                              annual_ctc=Decimal('360000'), monthly_ctc=Decimal('30000'))
        adj = self.saved()
        before = EmployeePayslip.objects.filter(pk=slip.pk).values().get()
        self.assertEqual(self.delete(adj).status_code, 400)
        self.assertEqual(EmployeePayslip.objects.filter(pk=slip.pk).values().get(), before)


class PerformanceAllowanceReleaseTests(Base):
    def test_locked_month_blocks_release_add_and_delete(self):
        self.cycle(1, status=PayrollCycle.STATUS_PAID)
        self.assertEqual(self.add(PayrollAdjustment.PA_RELEASE).status_code, 400)
        release = self.saved(PayrollAdjustment.PA_RELEASE)
        self.assertEqual(self.delete(release).status_code, 400)
        self.assertTrue(PayrollAdjustment.objects.filter(pk=release.pk).exists())

    def test_release_delete_keeps_its_own_audit_action_only(self):
        release = self.saved(PayrollAdjustment.PA_RELEASE)
        self.assertEqual(self.delete(release).status_code, 200)
        self.assertEqual(len(self.audits('payroll_pa_release_removed')), 1)
        self.assertEqual(self.audits('payroll_adjustment_removed'), [])


class AuditTests(Base):
    def test_add_is_audited_with_all_fields(self):
        resp = self.add('deduction', amount='2500.50')
        self.assertEqual(resp.status_code, 201, resp.data)
        [entry] = self.audits('payroll_adjustment_added')
        self.assertEqual(entry.changes, {'employee_id': 'SCA', 'branch': self.branch.branch_name, 'month': '2026-01',
                                         'type': 'deduction', 'label': 'Travel', 'amount': '2500.50',
                                         'source': 'manual'})
        self.assertEqual((entry.user_id, entry.module, entry.object_id, entry.branch),
                         (self.hr.pk, 'payroll', resp.data['data']['id'], self.branch.branch_name))
        self.assertTrue(entry.ip_address)

    def test_delete_is_audited_with_all_fields(self):
        adj = self.saved('arrear')
        self.assertEqual(self.delete(adj).status_code, 200)
        [entry] = self.audits('payroll_adjustment_removed')
        self.assertEqual(entry.changes, {'employee_id': 'SCA', 'branch': self.branch.branch_name, 'month': '2026-01',
                                         'type': 'arrear', 'label': 'Saved', 'amount': '700.00'})
        self.assertEqual((entry.user_id, entry.object_id), (self.hr.pk, str(adj.pk)))
        self.assertTrue(entry.ip_address)

    def test_second_delete_is_404_and_audited_once(self):
        adj = self.saved()
        self.assertEqual(self.delete(adj).status_code, 200)
        self.assertEqual(self.delete(adj).status_code, 404)
        self.assertEqual(len(self.audits('payroll_adjustment_removed')), 1)

    def test_import_audits_each_adjustment_plus_the_existing_summary(self):
        resp = self.send('SCA,addition,Festival Bonus,5000', 'SCB,arrear,March Arrear,1200')
        self.assertEqual(resp.status_code, 201, resp.data)
        entries = self.audits('payroll_adjustment_added')
        self.assertEqual(sorted((e.changes['employee_id'], e.changes['type'], e.changes['amount'], e.changes['source'])
                                for e in entries),
                         [('SCA', 'addition', '5000.00', 'import'), ('SCB', 'arrear', '1200.00', 'import')])
        self.assertEqual({e.object_id for e in entries},
                         {str(pk) for pk in PayrollAdjustment.objects.values_list('pk', flat=True)})
        self.assertEqual(len(self.audits('payroll_adjustments_imported')), 1)

    def test_refused_add_writes_no_audit(self):
        viewer = make_user('lock.viewer@test.com', role=make_role('lock_viewer', permission_codenames=['payroll.view']),
                           employee_id='LKV', full_name='Viewer', branch=self.branch.branch_name)
        client = APIClient()
        _login(client, viewer.email)
        self.assertEqual(self.add(client=client).status_code, 403)
        self.assertEqual(self.delete(self.saved(), client=client).status_code, 403)
        self.assertEqual(AuditLog.objects.filter(action__startswith='payroll_adjustment').count(), 0)


class ImportLockTests(Base):
    def test_preview_shows_the_lock_and_confirm_saves_nothing(self):
        run = self.cycle(1, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        SalaryTransferBatch.objects.create(cycle=run)
        resp = self.send('SCA,addition,X,10', dry_run=True)
        self.assertIn('A salary transfer exists for this run', self.messages(resp)[2])
        self.assertEqual(self.send('SCA,addition,X,10').status_code, 400)
        self.assertEqual(PayrollAdjustment.objects.count(), 0)

    def test_run_finalised_after_the_preview_blocks_the_whole_file(self):
        original = adj_imp.plan

        def plan_then_finalise(*args, **kwargs):
            out = original(*args, **kwargs)                 # validated while the month was still open
            self.cycle(1, status=PayrollCycle.STATUS_PAID)  # …then the run is paid before saving
            return out

        with mock.patch.object(adj_imp, 'plan', side_effect=plan_then_finalise):
            resp = self.send('SCA,addition,Festival Bonus,5000', 'SCB,deduction,Advance,1000')
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('Nothing was imported', resp.data['message'])
        self.assertEqual(PayrollAdjustment.objects.count(), 0)
        self.assertFalse(AuditLog.objects.filter(action__in=['payroll_adjustment_added',
                                                             'payroll_adjustments_imported']).exists())

    def test_month_cycles_locks_rows_and_skips_cancelled(self):
        keep = self.cycle(1, status=PayrollCycle.STATUS_DRAFT)
        self.cycle(1, status=PayrollCycle.STATUS_CANCELLED)
        self.assertEqual([c.pk for c in adj_imp.month_cycles(JAN)], [keep.pk])
        from django.db import transaction
        with transaction.atomic():
            self.assertEqual([c.pk for c in adj_imp.month_cycles(JAN, for_update=True)], [keep.pk])
