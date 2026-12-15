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
