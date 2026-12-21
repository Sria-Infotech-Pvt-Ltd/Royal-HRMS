"""Payroll committee (L1) approval of a calculated payroll: the dispatch gate, who may decide (permission, Company Code scope,
never the preparer), the required number of approvals, send-back, the reset on recalculation, the settings guard and the notices."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.branch.models import Branch, City, State
from apps.notifications.models import Notification
from apps.payroll.models import EmployeePayslip, PayrollCommitteeDecision, PayrollCycle, PayrollSettings
from apps.payroll.services_committee import on_payroll_calculated
from apps.payroll.services_ctc_breakdown import CALCULATION_VERSION

COMMITTEE = 'payroll.committee_approve'


def _branch(code: str) -> Branch:
    state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
    city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
    return Branch.objects.create(
        branch_code=code, branch_name=f'Branch {code}', address='Test Address', state=state, city=city,
        latitude=Decimal('17.4'), longitude=Decimal('78.4'), allowed_radius_meters=150, geofencing_enabled=True,
    )


class CommitteeApprovalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.payroll_settings = PayrollSettings.objects.create(committee_approval_enabled=True, committee_l1_required_approvals=1)
        self.branch = _branch('CMA')
        self.other_branch = _branch('CMB')
        name = self.branch.branch_name
        self.hr = make_user('cm-hr@example.com', role=make_role('cm_hr', permission_codenames=['payroll.view', 'payroll.edit']), branch=name)
        member_role = make_role('cm_member', permission_codenames=[COMMITTEE])
        self.member1 = make_user('cm-m1@example.com', role=member_role, branch=name)
        self.member2 = make_user('cm-m2@example.com', role=member_role, branch=name)
        self.outsider = make_user('cm-out@example.com', role=member_role, branch=self.other_branch.branch_name)
        self.admin = make_user('cm-admin@example.com', role=make_role('cm_admin', permission_codenames=[COMMITTEE, 'settings.edit']))
        employee = make_user('cm-emp@example.com', role=make_role('cm_emp'), branch=name, department='Sales', employee_id='CM001')
        self.cycle = PayrollCycle.objects.create(
            cycle_start=datetime.date(2026, 10, 1), cycle_end=datetime.date(2026, 10, 31), pay_date=datetime.date(2026, 11, 1),
            created_by=self.hr, processed_by=self.hr, branch=self.branch, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED,
        )
        EmployeePayslip.objects.create(
            cycle=self.cycle, employee=employee, annual_ctc=Decimal('600000.00'), monthly_ctc=Decimal('50000.00'),
            gross_earnings=Decimal('50000.00'), total_deductions=Decimal('5000.00'), net_pay=Decimal('45000.00'), total_working_days=26,
            calculation_version=CALCULATION_VERSION,   # current engine output: dispatch refuses previous-calculation payslips
        )

    # ── helpers ───────────────────────────────────────────────────────────────
    def _as(self, user):
        self.client.force_authenticate(user)
        return self.client

    def _decide(self, user, decision='approve', note=''):
        url = reverse('payroll-committee-decide', kwargs={'pk': self.cycle.pk})
        return self._as(user).post(url, {'decision': decision, 'note': note}, format='json')

    def _dispatch(self):
        return self._as(self.hr).post(reverse('payslip-dispatch', kwargs={'cycle_pk': self.cycle.pk}), format='json')

    def _status(self, user):
        return self._as(user).get(reverse('payroll-committee-status', kwargs={'pk': self.cycle.pk}))

    # ── the gate ──────────────────────────────────────────────────────────────
    def test_dispatch_is_blocked_until_the_committee_approves(self):
        self.assertEqual(self._dispatch().status_code, 409)
        resp = self._decide(self.member1)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data['data']['is_approved'])
        self.assertEqual(self._dispatch().status_code, 200)

    def test_dispatch_is_not_gated_when_the_committee_is_switched_off(self):
        self.payroll_settings.committee_approval_enabled = False
        self.payroll_settings.save()
        self.assertEqual(self._dispatch().status_code, 200)

    # ── who may decide ────────────────────────────────────────────────────────
    def test_the_person_who_calculated_the_payroll_cannot_approve_it(self):
        self.cycle.processed_by = self.member1
        self.cycle.save()
        resp = self._decide(self.member1)
        self.assertEqual(resp.status_code, 409)
        self.assertIn('prepared', resp.data['message'])

    def test_the_person_who_created_the_cycle_cannot_approve_it(self):
        self.cycle.created_by = self.member1
        self.cycle.save()
        self.assertEqual(self._decide(self.member1).status_code, 409)

    def test_payroll_staff_without_the_committee_permission_cannot_decide(self):
        self.assertEqual(self._decide(self.hr).status_code, 403)
        self.assertFalse(self._status(self.hr).data['data']['can_decide'])

    def test_a_member_of_another_company_code_cannot_see_or_decide(self):
        self.assertEqual(self._status(self.outsider).status_code, 404)
        self.assertEqual(self._decide(self.outsider).status_code, 404)
        queue = self._as(self.outsider).get(reverse('payroll-committee-pending'))
        self.assertEqual(queue.data['data']['results'], [])

    def test_a_settings_admin_member_covers_every_company_code(self):
        self.assertEqual(self._decide(self.admin).status_code, 200)

    # ── approvals, send-back, reset ───────────────────────────────────────────
    def test_two_required_approvals_need_two_different_members(self):
        self.payroll_settings.committee_l1_required_approvals = 2
        self.payroll_settings.save()
        first = self._decide(self.member1)
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.data['data']['is_approved'])
        self.assertEqual(self._decide(self.member1).status_code, 409)  # no second vote from the same person
        self.assertEqual(self._dispatch().status_code, 409)
        self.assertTrue(self._decide(self.member2).data['data']['is_approved'])
        self.assertEqual(self._dispatch().status_code, 200)

    def test_send_back_needs_a_reason_and_stops_the_review(self):
        self.assertEqual(self._decide(self.member1, 'send_back').status_code, 400)
        resp = self._decide(self.member1, 'send_back', 'LOP for two people looks wrong')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['data']['is_sent_back'])
        self.assertEqual(self._decide(self.member2).status_code, 409)
        blocked = self._dispatch()
        self.assertEqual(blocked.status_code, 409)
        self.assertIn('sent this payroll back', blocked.data['message'])

    def test_recalculating_clears_the_review_and_keeps_the_old_decisions(self):
        self._decide(self.member1)
        on_payroll_calculated(self.cycle, self.hr)
        self.cycle.refresh_from_db()
        self.assertIsNone(self.cycle.committee_l1_approved_at)
        self.assertFalse(PayrollCommitteeDecision.objects.get(member=self.member1).is_current)
        self.assertTrue(AuditLog.objects.filter(action='payroll_committee_review_reset', object_id=str(self.cycle.pk)).exists())
        self.assertEqual(self._dispatch().status_code, 409)
        self.assertEqual(self._decide(self.member1).status_code, 200)  # may approve the new figures
        self.assertEqual(self._status(self.member1).data['data']['superseded_count'], 1)

    # ── what the committee sees ───────────────────────────────────────────────
    def test_status_shows_totals_and_departments_but_no_individual_pay(self):
        data = self._status(self.member1).data['data']
        self.assertTrue(data['can_decide'])
        self.assertEqual(Decimal(data['totals']['net']), Decimal('45000.00'))
        self.assertEqual(data['departments'], [{'department': 'Sales', 'headcount': 1, 'net': Decimal('45000.00')}])
        self.assertNotIn('payslips', data)

    def test_queue_lists_the_cycle_for_a_member_in_scope(self):
        rows = self._as(self.member1).get(reverse('payroll-committee-pending')).data['data']['results']
        self.assertEqual([row['cycle_id'] for row in rows], [str(self.cycle.pk)])
        self.assertTrue(rows[0]['can_decide'])

    # ── settings guard ────────────────────────────────────────────────────────
    def test_only_a_settings_admin_can_change_committee_settings(self):
        url = reverse('payroll-settings')
        # Saving payroll settings at all needs payroll.edit; the committee fields need settings.edit on top.
        settings_admin = make_user('cm-sa@example.com', role=make_role('cm_sa', permission_codenames=['payroll.edit', 'settings.edit']))
        self.assertEqual(self._as(self.hr).put(url, {'committee_approval_enabled': False}, format='json').status_code, 403)
        self.assertEqual(self._as(self.hr).put(url, {'employee_query_window_hours': 48}, format='json').status_code, 200)
        self.assertEqual(self._as(settings_admin).put(url, {'committee_l1_required_approvals': 2}, format='json').status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action='payroll_committee_settings_changed').exists())
        self.assertEqual(self._as(settings_admin).put(url, {'committee_l1_required_approvals': 0}, format='json').status_code, 400)

    # ── notices ───────────────────────────────────────────────────────────────
    def test_calculation_notifies_members_in_scope_but_not_the_preparer(self):
        with self.captureOnCommitCallbacks(execute=True):
            on_payroll_calculated(self.cycle, self.hr)
        notified = set(Notification.objects.filter(reference_id=f'committee:{self.cycle.pk}').values_list('user__email', flat=True))
        self.assertEqual(notified, {'cm-m1@example.com', 'cm-m2@example.com', 'cm-admin@example.com'})

    def test_send_back_tells_the_preparer_why(self):
        with self.captureOnCommitCallbacks(execute=True):
            self._decide(self.member1, 'send_back', 'Bonus missing for Sales')
        notice = Notification.objects.get(user=self.hr, reference_id=f'committee-decision:{self.cycle.pk}')
        self.assertIn('Bonus missing for Sales', notice.message)
        self.assertFalse(notice.is_for_approver)
