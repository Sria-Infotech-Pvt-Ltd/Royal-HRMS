"""Onboarding submission is safe to repeat and always reports the real status.

The portal's "Check Approval Status" and its submitted/approved screens rely
on the status the backend returns (GET /onboarding/ and the submit reply);
HR is notified once per submission even if the candidate clicks twice.
"""
from __future__ import annotations

from unittest import mock

from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.tests_onboarding_requirements import Base

NOTIFY = 'apps.accounts.tasks.send_onboarding_submitted_notification_task.apply_async'


class SubmitStatusTests(Base):
    def setUp(self):
        super().setUp()
        self.attach_required_documents()

    def _submit_counting_notifications(self):
        with mock.patch(NOTIFY) as queued, self.captureOnCommitCallbacks(execute=True):
            resp = self.submit()
        return resp, queued.call_count

    def test_submit_returns_the_new_status_and_notifies_hr_once(self):
        resp, notified = self._submit_counting_notifications()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['onboarding_status'], User.ONBOARDING_SUBMITTED)
        self.assertEqual(notified, 1)
        self.assertEqual(self.state()['onboarding_status'], User.ONBOARDING_SUBMITTED)

    def test_repeat_submission_is_refused_with_the_status_and_no_second_notification(self):
        self._submit_counting_notifications()
        resp, notified = self._submit_counting_notifications()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['data']['onboarding_status'], User.ONBOARDING_SUBMITTED)
        self.assertEqual(notified, 0)

    def test_after_approval_submit_reports_complete(self):
        self._submit_counting_notifications()
        User.objects.filter(pk=self.user.pk).update(onboarding_status=User.ONBOARDING_COMPLETE)
        resp, notified = self._submit_counting_notifications()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['data']['onboarding_status'], User.ONBOARDING_COMPLETE)
        self.assertEqual(notified, 0)
        self.assertEqual(self.state()['onboarding_status'], User.ONBOARDING_COMPLETE)

    def test_submission_alone_never_reports_approval(self):
        self._submit_counting_notifications()
        state = self.state()
        self.assertEqual(state['onboarding_status'], User.ONBOARDING_SUBMITTED)
        self.assertTrue(state['locked'])
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.onboarding_status, User.ONBOARDING_COMPLETE)

    def test_employee_dashboard_api_is_closed_before_approval(self):
        self._submit_counting_notifications()
        self.assertEqual(self.client.get('/api/dashboard/employee/kpis/').status_code, 403)


class SendBackForCorrectionsTests(Base):
    """HR sends an application back: remarks are required and shown to the
    employee, nothing they saved is lost, and they can correct and resubmit
    any number of times. Only HR approval sets 'complete'."""

    def setUp(self):
        super().setUp()
        self.attach_required_documents()
        from apps.accounts.factories import make_role, make_user
        from apps.accounts.tests_onboarding_face_gate import _login
        from rest_framework.test import APIClient
        self.hr = make_user('sendback.hr@test.com',
                            role=make_role('sendback_hr', permission_codenames=['onboarding.approve']))
        self.hr_client = APIClient()
        _login(self.hr_client, 'sendback.hr@test.com')
        with mock.patch(NOTIFY), self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.submit().status_code, 200)

    def send_back(self, remarks):
        return self.hr_client.post(reverse('onboarding-approve', args=[self.user.pk]),
                                   {'decision': 'reject', 'remarks': remarks}, format='json')

    def _status(self):
        self.user.refresh_from_db()
        return self.user.onboarding_status

    def test_send_back_without_remarks_is_refused(self):
        for remarks in ('', '   '):
            resp = self.send_back(remarks)
            self.assertEqual(resp.status_code, 400, resp.data)
            self.assertIn('remarks', resp.data['message'])
        resp = self.hr_client.post(reverse('onboarding-approve', args=[self.user.pk]),
                                   {'decision': 'reject'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self._status(), User.ONBOARDING_SUBMITTED)

    def test_status_and_remarks_reach_the_employee_and_editing_reopens(self):
        self.assertEqual(self.send_back('  Please upload a clear PAN card document.  ').status_code, 200)
        state = self.state()
        self.assertEqual(state['onboarding_status'], User.ONBOARDING_REJECTED)
        self.assertFalse(state['locked'])
        self.assertEqual(state['returned_remarks'], 'Please upload a clear PAN card document.')
        resp = self.client.patch(reverse('onboarding-step', args=[0]), {'father_name': 'Corrected'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_saved_details_and_documents_survive_the_round_trip(self):
        from apps.accounts.models import EmployeeDocument
        docs_before = EmployeeDocument.objects.filter(user=self.user).count()
        state_before = self.state()
        self.send_back('Update your previous employment details.')
        state_after = self.state()
        self.assertEqual(EmployeeDocument.objects.filter(user=self.user).count(), docs_before)
        self.assertEqual(state_after['father_name'], state_before['father_name'])
        self.assertEqual(sorted(state_after['completed_steps']), sorted(state_before['completed_steps']))

    def test_resubmit_returns_to_review_and_notifies_hr_each_cycle(self):
        for note in ('First correction.', 'Second correction.'):
            self.assertEqual(self.send_back(note).status_code, 200)
            self.assertEqual(self.state()['returned_remarks'], note)
            with mock.patch(NOTIFY) as queued, self.captureOnCommitCallbacks(execute=True):
                resp = self.submit()
            self.assertEqual(resp.status_code, 200, resp.data)
            self.assertEqual(queued.call_count, 1)
            self.assertEqual(self._status(), User.ONBOARDING_SUBMITTED)
            # Back in HR's review queue.
            queue = self.hr_client.get(reverse('onboarding-approvals')).data['data']
            rows = queue.get('results', queue) if isinstance(queue, dict) else queue
            self.assertIn(str(self.user.pk), {str(r.get('id')) for r in rows})

    def test_only_hr_approval_sets_complete(self):
        self.send_back('Fix PAN.')
        with mock.patch(NOTIFY), self.captureOnCommitCallbacks(execute=True):
            self.submit()
        self.assertEqual(self._status(), User.ONBOARDING_SUBMITTED)   # submitted, not approved
        self.assertNotEqual(self.state()['onboarding_status'], User.ONBOARDING_COMPLETE)

    def test_employee_cannot_send_back_their_own_application(self):
        resp = self.client.post(reverse('onboarding-approve', args=[self.user.pk]),
                                {'decision': 'reject', 'remarks': 'x'}, format='json')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self._status(), User.ONBOARDING_SUBMITTED)
