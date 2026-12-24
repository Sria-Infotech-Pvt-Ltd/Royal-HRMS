"""HRM-04 and HRM-02 regression tests.

HRM-04: filing (or listing) a separation for another employee must be limited to the filer's branch / direct reports.
HRM-02: a settlement can only be finalized once the separation request is approved (not pending / rejected / cancelled).
"""
from __future__ import annotations

import datetime

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests_employee_scope import build_world
from apps.hrms.models import (
    SEP_APPROVED, SEP_CANCELLED, SEP_PENDING, SEP_REJECTED, SEP_SETTLEMENT_FINALIZED, SeparationRequest,
)


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _payload(employee_id: str) -> dict:
    today = datetime.date.today()
    return {
        'employee_id': employee_id, 'separation_type': 'termination', 'reason': 'personal_reason',
        'request_date': today.isoformat(), 'proposed_last_working_day': (today + datetime.timedelta(days=30)).isoformat(),
    }


class SeparationCreateScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = build_world()
        role = make_role('sep_hr', permission_codenames=['employees.view', 'separation.approve'])
        cls.hr = make_user('sep_hr@test.com', role=role, branch=cls.w.hyd.branch_name)
        cls.hr_nobranch = make_user('sep_hr_nb@test.com', role=role, branch='')
        cls.admin = make_user('sep_admin@test.com', role=make_role('sep_admin', permission_codenames=['settings.edit', 'employees.view', 'separation.approve']), branch=cls.w.hyd.branch_name)
        cls.manager = make_user('sep_mgr@test.com', role=make_role('sep_mgr', permission_codenames=['employees.view', 'separation.approve'], can_manage_team=True), branch=cls.w.hyd.branch_name)
        cls.report = make_user('sep_report@test.com', branch=cls.w.hyd.branch_name, reporting_manager=cls.manager, employee_id='SEP-REP')
        cls.own_branch = make_user('sep_own@test.com', branch=cls.w.hyd.branch_name, employee_id='SEP-OWN')
        cls.other_branch = make_user('sep_other@test.com', branch=cls.w.blr.branch_name, employee_id='SEP-OTHER')

    def _file(self, user, employee_id):
        return _client(user).post(reverse('separation-request-list'), _payload(employee_id), format='json')

    # -- reproduced failure: cross-branch filing ------------------------------------------------------------------------
    def test_hr_cannot_file_for_an_employee_in_another_branch(self):
        response = self._file(self.hr, 'SEP-OTHER')
        self.assertEqual(response.status_code, 404, getattr(response, 'data', None))
        self.assertFalse(SeparationRequest.objects.filter(employee=self.other_branch).exists())

    def test_manager_cannot_file_for_a_non_report(self):
        self.assertEqual(self._file(self.manager, 'SEP-OWN').status_code, 404)
        self.assertFalse(SeparationRequest.objects.filter(employee=self.own_branch).exists())

    def test_branchless_hr_cannot_file_for_another_branch(self):
        self.assertEqual(self._file(self.hr_nobranch, 'SEP-OTHER').status_code, 404)

    def test_listing_another_branch_employee_is_not_found(self):
        response = _client(self.hr).get(reverse('separation-request-list'), {'employee_id': 'SEP-OTHER'})
        self.assertEqual(response.status_code, 404)

    # -- negative: permission still required ----------------------------------------------------------------------------
    def test_a_plain_employee_cannot_file_for_someone_else(self):
        self.assertEqual(self._file(self.own_branch, 'SEP-REP').status_code, 403)

    # -- legitimate flows are preserved ---------------------------------------------------------------------------------
    def test_hr_can_file_for_an_employee_in_their_own_branch(self):
        response = self._file(self.hr, 'SEP-OWN')
        self.assertEqual(response.status_code, 201, getattr(response, 'data', None))

    def test_manager_can_file_for_a_direct_report(self):
        self.assertEqual(self._file(self.manager, 'SEP-REP').status_code, 201)

    def test_settings_edit_admin_keeps_cross_branch_access(self):
        self.assertEqual(self._file(self.admin, 'SEP-OTHER').status_code, 201)

    def test_hr_can_list_their_own_branch_employee(self):
        self.assertEqual(_client(self.hr).get(reverse('separation-request-list'), {'employee_id': 'SEP-OWN'}).status_code, 200)


class SettlementFinalizeStateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = build_world()
        cls.finance = make_user('sep_fin@test.com', role=make_role('sep_fin', permission_codenames=['payroll.edit', 'employees.view', 'separation.approve']), branch=cls.w.hyd.branch_name)
        cls.hr = make_user('sep_hr2@test.com', role=make_role('sep_hr2', permission_codenames=['employees.view', 'separation.approve']), branch=cls.w.hyd.branch_name)
        cls.employee = make_user('sep_emp2@test.com', branch=cls.w.hyd.branch_name, employee_id='SEP-E2')

    def setUp(self):
        created = _client(self.hr).post(reverse('separation-request-list'), _payload('SEP-E2'), format='json')
        self.assertEqual(created.status_code, 201, getattr(created, 'data', None))
        self.request_id = created.data['data']['id'] if 'data' in created.data else created.data['id']
        # Compute the draft settlement, as the page does on open.
        self.assertEqual(_client(self.finance).get(reverse('separation-settlement', kwargs={'request_id': self.request_id})).status_code, 200)

    def _finalize(self):
        return _client(self.finance).post(reverse('separation-settlement-finalize', kwargs={'request_id': self.request_id}), {}, format='json')

    def _set_status(self, value):
        SeparationRequest.objects.filter(pk=self.request_id).update(status=value)

    # -- reproduced failure ----------------------------------------------------------------------------------------------
    def test_finalize_is_refused_while_the_separation_is_pending(self):
        response = self._finalize()
        self.assertEqual(response.status_code, 409, getattr(response, 'data', None))
        self.assertNotEqual(SeparationRequest.objects.get(pk=self.request_id).settlement.status, SEP_SETTLEMENT_FINALIZED)

    def test_finalize_is_refused_for_rejected_and_cancelled_requests(self):
        for state in (SEP_REJECTED, SEP_CANCELLED):
            with self.subTest(state=state):
                self._set_status(state)
                self.assertEqual(self._finalize().status_code, 409)

    # -- negative / preserved --------------------------------------------------------------------------------------------
    def test_finalize_still_needs_payroll_edit(self):
        self._set_status(SEP_APPROVED)
        response = _client(self.hr).post(reverse('separation-settlement-finalize', kwargs={'request_id': self.request_id}), {}, format='json')
        self.assertEqual(response.status_code, 403)

    def test_finalize_works_once_the_separation_is_approved(self):
        self._set_status(SEP_APPROVED)
        response = self._finalize()
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        self.assertEqual(SeparationRequest.objects.get(pk=self.request_id).settlement.status, SEP_SETTLEMENT_FINALIZED)

    def test_a_pending_draft_can_still_be_edited_before_approval(self):
        self.assertEqual(self._set_status(SEP_PENDING), None)
        response = _client(self.finance).patch(reverse('separation-settlement', kwargs={'request_id': self.request_id}), {}, format='json')
        self.assertEqual(response.status_code, 200)
