"""Regression tests for the Performance & Appraisals module: the stage rules of the self-review -> manager-review ->
HR -> approval steps (ordering, locks, who may act), goal assignment, results hidden from the employee until published,
maker-checker on approval, and scope. Cycles are in tests_appraisal_cycles.py; the end-to-end run with every role is in
tests_appraisal_flow.py.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.performance.appraisal_test_support import BRANCH, ApiActor, make_cycle, make_people
from apps.performance.models import PerformanceReview
from apps.performance.services_appraisal_cycle import launch


class ReviewSubmissionFlowTests(TestCase):
    """The self-review -> manager-review stage rules: ordering (the manager cannot act first), locking (no re-edit or
    resubmission), and who may act on someone else's appraisal (only its reviewer, or HR in scope)."""

    def setUp(self):
        cache.clear()
        self.people = make_people('sub')
        self.cycle = make_cycle(self.people.hr, status='active')
        launch(self.cycle, self.people.hr)
        self.review = PerformanceReview.objects.get(cycle=self.cycle, employee=self.people.employee)
        self.employee = ApiActor(self.people.employee)
        self.manager = ApiActor(self.people.manager)

    def _submit_self(self):
        self.employee.call('patch', reverse('my-review'), {'key_strengths': 'Delivery focus', 'self_rating': '4'})
        return self.employee.call('post', reverse('submit-my-review'))

    def _manager_fields(self):
        return {'manager_rating': '4', 'manager_notes': 'Solid year', 'manager_development_plan': 'Mentor two juniors',
                'manager_next_checkin': '2027-05-01'}

    def test_employee_can_save_and_submit_self_review(self):
        code, body = self._submit_self()
        self.assertEqual((code, body['data']['status']), (200, 'self_review'), body)

    def test_submit_needs_the_overall_self_rating(self):
        self.assertEqual(self.employee.call('post', reverse('submit-my-review'))[0], 400)

    def test_self_review_cannot_be_edited_or_submitted_again(self):
        self.assertEqual(self._submit_self()[0], 200)
        self.assertEqual(self.employee.call('patch', reverse('my-review'), {'key_strengths': 'Changed'})[0], 409)
        self.assertEqual(self.employee.call('post', reverse('submit-my-review'))[0], 409)

    def test_employee_cannot_add_goals_themselves(self):
        self.assertEqual(self.employee.call('post', reverse('my-goals'), {'title': 'My own goal'})[0], 405)

    def test_manager_cannot_act_before_self_review_submitted(self):
        url = reverse('manager-review-detail', args=[self.review.id])
        self.assertEqual(self.manager.call('patch', url, {'manager_rating': '4'})[0], 409)
        self.assertEqual(self.manager.call('post', reverse('submit-manager-review', args=[self.review.id]))[0], 409)

    def test_manager_can_review_once(self):
        self._submit_self()
        url = reverse('manager-review-detail', args=[self.review.id])
        self.assertEqual(self.manager.call('patch', url, self._manager_fields())[0], 200)
        submit = reverse('submit-manager-review', args=[self.review.id])
        self.assertEqual(self.manager.call('post', submit)[0], 200)
        self.assertEqual(self.manager.call('post', submit)[0], 409)

    def test_reporting_manager_must_supply_plan_and_checkin(self):
        self._submit_self()
        self.manager.call('patch', reverse('manager-review-detail', args=[self.review.id]),
                          {'manager_rating': '4', 'manager_notes': 'ok'})
        self.assertEqual(self.manager.call('post', reverse('submit-manager-review', args=[self.review.id]))[0], 400)

    def test_rating_outside_the_scale_is_rejected(self):
        self._submit_self()
        code, _ = self.manager.call('patch', reverse('manager-review-detail', args=[self.review.id]),
                                    {'manager_rating': '9'})
        self.assertEqual(code, 400)

    def test_people_outside_the_review_cannot_see_or_act_on_it(self):
        self._submit_self()
        stranger = ApiActor(make_user('sub-stranger@example.com', role=make_role('sub_stranger')))
        url = reverse('manager-review-detail', args=[self.review.id])
        self.assertEqual(stranger.call('patch', url, {'manager_rating': '5'})[0], 404)
        self.assertEqual(ApiActor(self.people.outsider_hr).call('get', url)[0], 404)

    def test_hr_in_scope_can_act_for_the_manager(self):
        self._submit_self()
        code, body = ApiActor(self.people.hr).call('patch', reverse('manager-review-detail', args=[self.review.id]),
                                                   {'manager_rating': '5'})
        self.assertEqual(code, 200, body)


class AppraisalWorkflowTests(TestCase):
    """Return to the employee, results hidden until published, HR calibration, maker-checker on approval, returning to
    HR, cancelling, and the acknowledgement."""

    def setUp(self):
        cache.clear()
        self.people = make_people('wf')
        self.cycle = make_cycle(self.people.hr, status='active')
        launch(self.cycle, self.people.hr)
        self.review = PerformanceReview.objects.get(cycle=self.cycle, employee=self.people.employee)
        self.employee, self.manager = ApiActor(self.people.employee), ApiActor(self.people.manager)
        self.hr, self.approver = ApiActor(self.people.hr), ApiActor(self.people.approver)
        self.employee.call('patch', reverse('my-review'), {'self_rating': '4'})
        self.employee.call('post', reverse('submit-my-review'))

    def _url(self, name):
        return reverse(name, args=[self.review.id])

    def _manager_submit(self):
        self.manager.call('patch', self._url('manager-review-detail'), {
            'manager_rating': '4', 'manager_notes': 'Strong', 'manager_development_plan': 'Lead a project',
            'manager_next_checkin': '2027-05-01', 'manager_remarks': 'Internal note'})
        return self.manager.call('post', self._url('submit-manager-review'))

    def _to_published(self):
        self._manager_submit()
        self.hr.call('post', self._url('calibrate-review'), {'mode': 'adjust', 'final_rating': '5', 'reason': 'Peer data'})
        self.approver.call('post', self._url('approve-review'))
        return self.hr.call('post', self._url('publish-review'))

    def test_return_requires_reason_and_reopens_the_self_review(self):
        self.assertEqual(self.manager.call('post', self._url('return-review'))[0], 400)
        code, body = self.manager.call('post', self._url('return-review'), {'reason': 'Add evidence'})
        self.assertEqual((code, body['data']['status']), (200, 'returned'), body)
        self.assertEqual(self.employee.call('patch', reverse('my-review'), {'key_strengths': 'More'})[0], 200)
        self.assertEqual(self.employee.call('post', reverse('submit-my-review'))[0], 200)

    def test_employee_cannot_return_their_own_review(self):
        self.assertEqual(self.employee.call('post', self._url('return-review'), {'reason': 'x'})[0], 403)

    def test_cannot_return_after_manager_submitted(self):
        self.assertEqual(self._manager_submit()[0], 200)
        self.assertEqual(self.manager.call('post', self._url('return-review'), {'reason': 'late'})[0], 409)

    def test_adjusting_the_rating_needs_a_reason(self):
        self._manager_submit()
        code, _ = self.hr.call('post', self._url('calibrate-review'), {'mode': 'adjust', 'final_rating': '5'})
        self.assertEqual(code, 400)

    def test_results_are_hidden_from_the_employee_until_published(self):
        self.assertEqual(self._manager_submit()[0], 200)
        before = self.employee.call('get', reverse('my-review'))[1]['data']
        for field in ('manager_rating', 'manager_notes', 'manager_development_plan', 'final_rating', 'manager_remarks'):
            self.assertEqual(before[field], '', field)
        self.assertEqual(self._to_published()[0], 200)
        after = self.employee.call('get', reverse('my-review'))[1]['data']
        self.assertEqual((after['manager_rating'], after['final_rating']), ('4', '5'))
        self.assertEqual((after['manager_remarks'], after['calibration_note']), ('', ''))

    def test_the_calibrating_hr_user_and_the_reviewer_cannot_approve(self):
        self._manager_submit()
        role = make_role('wf_hr_approver', permission_codenames=['performance.manage_cycles', 'employees.approve'])
        calibrator = ApiActor(make_user('wf-hrapprover@example.com', role=role, branch=BRANCH))
        self.assertEqual(calibrator.call('post', self._url('calibrate-review'), {'mode': 'accept'})[0], 200)
        self.assertEqual(calibrator.call('post', self._url('approve-review'))[0], 403)
        self.assertEqual(self.manager.call('post', self._url('approve-review'))[0], 403)
        self.assertEqual(self.approver.call('post', self._url('approve-review'))[0], 200)

    def test_return_to_hr_reopens_calibration(self):
        self._manager_submit()
        self.hr.call('post', self._url('calibrate-review'), {'mode': 'accept'})
        self.assertEqual(self.approver.call('post', self._url('return-to-hr'))[0], 400)
        code, body = self.approver.call('post', self._url('return-to-hr'), {'reason': 'Check peer ratings'})
        self.assertEqual((code, body['data']['status']), (200, 'hr_calibration'), body)

    def test_hr_can_cancel_with_a_reason(self):
        self.assertEqual(self.hr.call('post', self._url('cancel-review'))[0], 400)
        code, body = self.hr.call('post', self._url('cancel-review'), {'reason': 'Joined the wrong cycle'})
        self.assertEqual((code, body['data']['status']), (200, 'cancelled'), body)

    def test_acknowledge_stores_the_comment(self):
        self.assertEqual(self._to_published()[0], 200)
        code, body = self.employee.call('post', self._url('acknowledge-review'), {'comment': 'Thanks'})
        self.assertEqual((code, body['data']['acknowledgement_comment'], body['data']['status']),
                         (200, 'Thanks', 'acknowledged'), body)
        self.assertEqual(self.employee.call('post', self._url('acknowledge-review'))[0], 409)

    def test_team_list_shows_only_the_reviewers_appraisals(self):
        rows = self.manager.call('get', reverse('team-review-list'))[1]['data']['results']
        self.assertEqual([row['id'] for row in rows], [str(self.review.id)])
        self.assertEqual(ApiActor(self.people.approver).call('get', reverse('team-review-list'))[1]['data']['results'],
                         [])

    def test_goals_endpoint_is_limited_to_people_who_may_see_the_review(self):
        url = self._url('review-goals')
        self.assertEqual(self.manager.call('get', url)[0], 200)
        self.assertEqual(self.hr.call('get', url)[0], 200)
        self.assertEqual(ApiActor(self.people.outsider_hr).call('get', url)[0], 404)
        self.assertEqual(self.manager.call('post', url, {'title': 'Late goal'})[0], 409)  # self-review already submitted


class FeedbackRequestTests(TestCase):
    """Who can be asked for feedback, and the respond/decline flow."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        role = make_role('fb_employee_test')
        self.boss = make_user('fbboss@test.com', role=role, password='TestPass123!', employee_id='FB0')
        self.me = make_user('fbme@test.com', role=role, password='TestPass123!', employee_id='FB1', reporting_manager=self.boss)
        self.peer = make_user('fbpeer@test.com', role=role, password='TestPass123!', employee_id='FB2', reporting_manager=self.boss)
        self.report = make_user('fbrep@test.com', role=role, password='TestPass123!', employee_id='FB3', reporting_manager=self.me)
        self.stranger = make_user('fbstr@test.com', role=role, password='TestPass123!', employee_id='FB4')

    def _as(self, user):
        self.client.force_authenticate(user=user)

    def _ask(self, recipient, topic='How did the launch go?'):
        return self.client.post(reverse('feedback-request-list'), {'recipient': str(recipient.id), 'topic': topic}, format='json')

    def test_colleagues_are_manager_peers_and_reports_only(self):
        self._as(self.me)
        rows = self.client.get(reverse('feedback-colleagues')).data['data']
        self.assertEqual({r['employee_id'] for r in rows}, {'FB0', 'FB2', 'FB3'})
        self.assertEqual(rows[0]['relation'], 'Reporting manager')

    def test_cannot_ask_someone_outside_the_working_circle_or_yourself(self):
        self._as(self.me)
        self.assertEqual(self._ask(self.stranger).status_code, 403)
        self.assertEqual(self._ask(self.me).status_code, 403)

    def test_topic_is_required_and_duplicates_are_blocked(self):
        self._as(self.me)
        self.assertEqual(self._ask(self.boss, topic='  ').status_code, 400)
        self.assertEqual(self._ask(self.boss).status_code, 201)
        self.assertEqual(self._ask(self.boss).status_code, 409)

    def test_only_the_recipient_can_respond_and_only_once(self):
        self._as(self.me)
        rid = self._ask(self.boss).data['data']['id']
        url = reverse('feedback-request-respond', args=[rid])
        self.assertEqual(self.client.post(url, {'response': 'x'}, format='json').status_code, 403)   # requester
        self._as(self.boss)
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 400)                  # empty
        done = self.client.post(url, {'response': 'Great launch'}, format='json')
        self.assertEqual(done.data['data']['status'], 'provided')
        self.assertEqual(self.client.post(url, {'response': 'again'}, format='json').status_code, 409)

    def test_recipient_can_decline_and_lists_are_scoped(self):
        self._as(self.me)
        rid = self._ask(self.peer).data['data']['id']
        self._as(self.peer)
        self.assertEqual(self.client.post(reverse('feedback-request-respond', args=[rid]), {'decline': True}, format='json').data['data']['status'], 'declined')
        self.assertEqual(len(self.client.get(reverse('feedback-request-list') + '?scope=for-me').data['data']['results']), 1)
        self.assertEqual(len(self.client.get(reverse('feedback-request-list')).data['data']['results']), 0)   # mine: none made
