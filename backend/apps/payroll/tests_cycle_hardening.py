"""Payroll hardening from the security and audit reviews: a cycle cannot be cancelled once its bank file exists, a payslip edit is
branch-scoped and audited and ends an earlier committee approval, and the cycle summaries stay inside the user's Company Code."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.branch.models import Branch, City, State
from apps.payroll.models import EmployeePayslip, PayrollCycle, PayrollSettings, SalaryTransferBatch


def _make_branch(code: str, name: str) -> Branch:
    state, _ = State.objects.get_or_create(code='KA', defaults={'name': 'Karnataka'})
    city, _ = City.objects.get_or_create(name='Bengaluru', state=state)
    return Branch.objects.create(
        branch_code=code, branch_name=name, address='Test Address', state=state, city=city,
        latitude=Decimal('12.9'), longitude=Decimal('77.6'), allowed_radius_meters=150,
    )


class _HardeningBase(TestCase):
    def setUp(self):
        cache.clear()
        PayrollSettings.objects.get_or_create(id='00000000-0000-0000-0000-000000000001')
        self.branch_a = _make_branch('HARDA', 'Hardening Branch A')
        self.branch_b = _make_branch('HARDB', 'Hardening Branch B')
        admin_role = make_role('hardening_admin', permission_codenames=['payroll.view', 'payroll.edit', 'settings.edit'])
        branch_role = make_role('hardening_branch_hr', permission_codenames=['payroll.view', 'payroll.edit'])
        self.admin = make_user('hardening-admin@test.com', role=admin_role)
        self.branch_hr = make_user('hardening-hr@test.com', role=branch_role, branch=self.branch_a.branch_name)
        self.employee = make_user('hardening-emp@test.com', role=make_role('hardening_emp'), employee_id='HARD001')
        self.cycle_a = self._cycle(self.branch_a, datetime.date(2026, 1, 1))
        self.cycle_b = self._cycle(self.branch_b, datetime.date(2026, 2, 1))
        self.slip_b = self._payslip(self.cycle_b)
        self.slip_a = self._payslip(self.cycle_a)

    def _cycle(self, branch, start):
        return PayrollCycle.objects.create(
            branch=branch, cycle_start=start, cycle_end=start + datetime.timedelta(days=27), pay_date=start + datetime.timedelta(days=30),
            created_by=self.admin, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED,
        )

    def _payslip(self, cycle):
        return EmployeePayslip.objects.create(
            cycle=cycle, employee=self.employee, annual_ctc=Decimal('600000.00'), monthly_ctc=Decimal('50000.00'),
            basic=Decimal('20000.00'), net_pay=Decimal('45000.00'), total_working_days=26, status=EmployeePayslip.STATUS_DRAFT,
        )

    def _client(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client



class CycleHardeningTests(_HardeningBase):
    # ---- cycle cancel versus the bank file -------------------------------------------------------------------------------
    def test_a_cycle_with_a_downloaded_bank_file_cannot_be_cancelled(self):
        SalaryTransferBatch.objects.create(
            cycle=self.cycle_a, status=SalaryTransferBatch.STATUS_CONFIRMED, confirmed_at=timezone.now(), file_generated_at=timezone.now(),
        )
        response = self._client(self.admin).post(reverse('payroll-cancel-cycle', kwargs={'pk': self.cycle_a.pk}), {'reason': 'Mistake'}, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('already been downloaded', response.data['message'])
        self.cycle_a.refresh_from_db()
        self.assertEqual(self.cycle_a.status, PayrollCycle.STATUS_PAYSLIPS_GENERATED)

    def test_a_cycle_with_a_confirmed_transfer_must_have_the_transfer_cancelled_first(self):
        SalaryTransferBatch.objects.create(cycle=self.cycle_a, status=SalaryTransferBatch.STATUS_CONFIRMED, confirmed_at=timezone.now())
        response = self._client(self.admin).post(reverse('payroll-cancel-cycle', kwargs={'pk': self.cycle_a.pk}), {'reason': 'Mistake'}, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('Cancel the salary transfer first', response.data['message'])

    def test_a_cycle_without_a_transfer_can_still_be_cancelled_and_is_audited(self):
        response = self._client(self.admin).post(reverse('payroll-cancel-cycle', kwargs={'pk': self.cycle_a.pk}), {'reason': 'Wrong month'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.cycle_a.refresh_from_db()
        self.assertEqual(self.cycle_a.status, PayrollCycle.STATUS_CANCELLED)
        self.assertTrue(AuditLog.objects.filter(action='payroll_cycle_cancelled', object_id=str(self.cycle_a.pk)).exists())

    # ---- payslip edit ---------------------------------------------------------------------------------------------------
    def test_a_branch_user_cannot_edit_another_branchs_payslip(self):
        response = self._client(self.branch_hr).patch(reverse('payslip-reimb-bonus', kwargs={'pk': self.slip_b.pk}), {'bonus': '999'}, format='json')
        self.assertEqual(response.status_code, 403, response.data)
        self.slip_b.refresh_from_db()
        self.assertEqual(self.slip_b.bonus, Decimal('0'))
        self.assertFalse(AuditLog.objects.filter(action='payroll_payslip_edited').exists())

    def test_a_payslip_edit_is_audited_and_ends_an_earlier_committee_approval(self):
        PayrollSettings.objects.update(enable_bonuses=True)
        PayrollCycle.objects.filter(pk=self.cycle_a.pk).update(committee_l1_approved_at=timezone.now())
        response = self._client(self.branch_hr).patch(reverse('payslip-reimb-bonus', kwargs={'pk': self.slip_a.pk}), {'bonus': '500'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        entry = AuditLog.objects.get(action='payroll_payslip_edited', object_id=str(self.slip_a.pk))
        self.assertEqual(entry.changes['before']['bonus'], '0.00')
        self.assertEqual(entry.changes['after']['bonus'], '500.00')
        self.cycle_a.refresh_from_db()
        self.assertIsNone(self.cycle_a.committee_l1_approved_at)
        self.assertTrue(AuditLog.objects.filter(action='payroll_committee_review_reset', object_id=str(self.cycle_a.pk)).exists())

    def test_a_finished_cycles_payslip_cannot_be_edited(self):
        PayrollCycle.objects.filter(pk=self.cycle_a.pk).update(status=PayrollCycle.STATUS_PAID)
        response = self._client(self.admin).patch(reverse('payslip-reimb-bonus', kwargs={'pk': self.slip_a.pk}), {'bonus': '5'}, format='json')
        self.assertEqual(response.status_code, 400, response.data)

    # ---- summaries stay inside the Company Code ----------------------------------------------------------------------------
    def test_the_cycle_summaries_refuse_another_branchs_cycle(self):
        client = self._client(self.branch_hr)
        self.assertEqual(client.get(reverse('cycle-expense-summary', kwargs={'cycle_pk': self.cycle_b.pk})).status_code, 403)
        self.assertEqual(client.get(reverse('cycle-referral-bonus-summary', kwargs={'cycle_pk': self.cycle_b.pk})).status_code, 403)
        self.assertEqual(client.get(reverse('cycle-expense-summary', kwargs={'cycle_pk': self.cycle_a.pk})).status_code, 200)
        self.assertEqual(self._client(self.admin).get(reverse('cycle-expense-summary', kwargs={'cycle_pk': self.cycle_b.pk})).status_code, 200)


class SeparateReleaseTests(_HardeningBase):
    """With the company setting on, whoever prepared a payroll cannot confirm its salary transfer or mark it paid."""

    def test_the_preparer_cannot_confirm_the_transfer_when_the_setting_is_on(self):
        PayrollSettings.objects.update(separate_payroll_release_required=True)
        response = self._client(self.admin).post(reverse('salary-transfer-confirm', kwargs={'cycle_pk': self.cycle_a.pk}))
        self.assertEqual(response.status_code, 403, response.data)
        self.assertIn('another person', response.data['message'])

    def test_the_setting_is_off_by_default(self):
        self.assertFalse(PayrollSettings.objects.first().separate_payroll_release_required)

    def test_a_downloaded_file_cannot_be_downloaded_again_after_payment(self):
        SalaryTransferBatch.objects.create(cycle=self.cycle_a, status=SalaryTransferBatch.STATUS_CONFIRMED, confirmed_at=timezone.now())
        PayrollCycle.objects.filter(pk=self.cycle_a.pk).update(status=PayrollCycle.STATUS_PAID)
        response = self._client(self.admin).get(reverse('salary-transfer-download', kwargs={'cycle_pk': self.cycle_a.pk}))
        self.assertEqual(response.status_code, 400, response.data)
