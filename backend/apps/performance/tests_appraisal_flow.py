"""The whole appraisal, end to end, as the people who take part in it: HR creates, previews and launches a cycle and
assigns KRA / KPI goals; the employee records progress and submits the self-review; the manager rates each goal and
recommends an increment; HR calibrates and forwards; a second person approves the appraisal and another decides the
increment; HR publishes; the employee acknowledges with a disagreement; closing the cycle completes it.
"""
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.performance.appraisal_test_support import (
    ApiActor, cycle_payload, make_goal_template, make_people,
)
from apps.performance.models import Goal, PerformanceReview, ReviewEvent

CONFIDENTIAL_TO_EMPLOYEE = ('hr_internal_remarks', 'manager_remarks', 'calibration_note', 'approval_remarks',
                            'proposed_increment_percent', 'hr_increment_percent')


class FullAppraisalFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.people = make_people('flow')
        self.template = make_goal_template()
        self.hr = ApiActor(self.people.hr)
        self.employee = ApiActor(self.people.employee)
        self.manager = ApiActor(self.people.manager)
        self.approver = ApiActor(self.people.approver)
        self.pay_approver = ApiActor(self.people.pay_approver)

    def _launch(self):
        code, body = self.hr.call('post', reverse('review-cycle-list'), cycle_payload(template=str(self.template.pk)))
        self.assertEqual(code, 201, body)
        cycle_id = body['data']['id']
        code, body = self.hr.call('get', reverse('review-cycle-preview', args=[cycle_id]))
        self.assertEqual(code, 200, body)
        self.assertEqual([row['name'] for row in body['data']['employees']], [self.people.employee.full_name])
        code, body = self.hr.call('post', reverse('review-cycle-launch', args=[cycle_id]))
        self.assertEqual((code, body['data']['added']), (200, 1), body)
        return PerformanceReview.objects.get(cycle_id=cycle_id, employee=self.people.employee)

    def _assign_goals(self, review):
        url = reverse('review-goals', args=[review.pk])
        for kpi, weight in (('Close tickets on time', 60), ('Automate the weekly report', 40)):
            code, body = self.hr.call('post', url, {'kra_name': 'Delivery', 'title': kpi, 'weight_percent': weight,
                                                    'target_metric': '95%', 'measurement_method': 'Ticket report'})
            self.assertEqual(code, 201, body)

    def _self_review(self):
        for goal, rating in zip(Goal.objects.order_by('-weight_percent'), ('4', '3')):
            code, body = self.employee.call('patch', reverse('my-goal-detail', args=[goal.pk]), {
                'self_rating': rating, 'actual_achievement': 'Done', 'completion_percent': 100, 'status': 'completed',
            })
            self.assertEqual(code, 200, body)
        code, body = self.employee.call('patch', reverse('my-review'), {
            'self_rating': '4', 'key_achievements': 'Shipped the portal', 'employee_comments': 'Good year',
        })
        self.assertEqual((code, body['data']['status']), (200, 'self_draft'), body)
        code, body = self.employee.call('post', reverse('submit-my-review'))
        self.assertEqual((code, body['data']['status']), (200, 'self_review'), body)
        # 70% goals (4 x 60 + 3 x 40) / 100 = 3.6, 30% overall 4 -> 3.72
        self.assertEqual(body['data']['self_score'], '3.72')

    def _manager_review(self, review):
        code, body = self.manager.call('get', reverse('team-review-list'))
        self.assertEqual([row['id'] for row in body['data']['results']], [str(review.pk)])
        for goal in Goal.objects.all():
            code, body = self.manager.call('patch', reverse('review-goal-detail', args=[review.pk, goal.pk]),
                                           {'manager_rating': '4', 'manager_comments': 'On target'})
            self.assertEqual(code, 200, body)
        code, body = self.manager.call('patch', reverse('manager-review-detail', args=[review.pk]), {
            'manager_rating': '5', 'manager_notes': 'Strong year', 'manager_development_plan': 'Lead a project',
            'manager_next_checkin': '2027-05-01', 'manager_strengths': 'Ownership', 'manager_remarks': 'Promote soon',
            'recommend_increment': True, 'proposed_increment_percent': '10',
        })
        self.assertEqual(code, 200, body)
        code, body = self.manager.call('post', reverse('submit-manager-review', args=[review.pk]))
        self.assertEqual((code, body['data']['status']), (200, 'hr_calibration'), body)
        self.assertEqual(body['data']['manager_score'], '4.30')  # 0.7 x 4 + 0.3 x 5

    def _calibrate_approve_publish(self, review):
        code, body = self.hr.call('post', reverse('calibrate-review', args=[review.pk]), {
            'mode': 'accept', 'hr_internal_remarks': 'Consistent with peers'})
        self.assertEqual((code, body['data']['status']), (200, 'final_approval'), body)
        code, body = self.approver.call('post', reverse('approve-review', args=[review.pk]), {'remarks': 'Agreed'})
        self.assertEqual((code, body['data']['status']), (200, 'approved'), body)
        code, body = self.hr.call('post', reverse('publish-review', args=[review.pk]))
        self.assertEqual(code, 409, body)  # the increment still needs a decision
        code, body = self.pay_approver.call('post', reverse('review-increment-decision', args=[review.pk]), {
            'decision': 'approved', 'effective_date': '2027-04-01'})
        self.assertEqual((code, body['data']['approved_increment_percent']), (200, '10.00'), body)
        code, body = self.hr.call('post', reverse('publish-review', args=[review.pk]))
        self.assertEqual((code, body['data']['status']), (200, 'published'), body)

    def test_full_flow_with_every_role(self):
        review = self._launch()
        self._assign_goals(review)
        self._self_review()
        before = self.employee.call('get', reverse('my-review'))[1]['data']
        self.assertEqual((before['manager_rating'], before['manager_score']), ('', None))
        self._manager_review(review)
        self._calibrate_approve_publish(review)

        code, body = self.employee.call('get', reverse('my-review'))
        data = body['data']
        self.assertEqual((data['final_rating'], data['final_score'], data['manager_rating']), ('4', '4.30', '5'))
        self.assertEqual((data['increment_decision'], data['approved_increment_percent']), ('approved', '10.00'))
        for field in CONFIDENTIAL_TO_EMPLOYEE:
            self.assertIn(data[field], ('', None), field)
        self.assertTrue(all(goal['manager_rating'] == '4' for goal in data['goals']))
        self.assertNotIn('calibration_accepted', [row['action'] for row in data['activity_history']])

        code, body = self.employee.call('post', reverse('acknowledge-review', args=[review.pk]), {
            'comment': 'Read it', 'disagree': True, 'disagreement_remarks': 'Expected a higher rating'})
        self.assertEqual((code, body['data']['status']), (200, 'acknowledged'), body)
        code, body = self.hr.call('patch', reverse('review-cycle-detail', args=[review.cycle_id]), {'status': 'closed'})
        self.assertEqual(code, 200, body)
        review.refresh_from_db()
        self.assertEqual(review.status, 'completed')
        actions = list(ReviewEvent.objects.filter(review=review).order_by('created_at').values_list('action', flat=True))
        self.assertEqual(actions, [
            'added_to_cycle', 'goals_assigned', 'goals_assigned', 'self_submitted', 'manager_submitted',
            'calibration_accepted', 'approved', 'increment_approved', 'published', 'disagreement_raised',
        ])

    def test_hr_dashboard_counts_follow_the_stages(self):
        review = self._launch()
        self._assign_goals(review)
        self._self_review()
        code, body = self.hr.call('get', reverse('hr-review-queue'), {'department': 'Appraisal QA'})
        self.assertEqual(code, 200, body)
        stats = body['data']['stats']
        self.assertEqual((stats['eligible'], stats['self_submitted'], stats['manager_pending'], stats['published']),
                         (1, 1, 1, 0))
        code, body = self.hr.call('get', reverse('hr-review-queue'), {'card': 'hr_pending'})
        self.assertEqual(body['data']['reviews']['count'], 0)

    def test_approver_queue_lists_only_reviews_waiting_for_them(self):
        review = self._launch()
        self._assign_goals(review)
        self._self_review()
        self._manager_review(review)
        self.hr.call('post', reverse('calibrate-review', args=[review.pk]), {'mode': 'accept'})
        code, body = self.approver.call('get', reverse('appraisal-approval-queue'))
        self.assertEqual([row['waiting_for'] for row in body['data']['results']], [['approve']])
        code, body = self.pay_approver.call('get', reverse('appraisal-approval-queue'))
        self.assertEqual([row['waiting_for'] for row in body['data']['results']], [['decide_increment']])
        code, body = self.manager.call('get', reverse('appraisal-approval-queue'))
        self.assertEqual(body['data']['results'], [])

    def test_employee_sees_the_rating_category_but_not_hr_increment_guidance(self):
        scale = self.template.rating_scale
        scale.points = [dict(point, increment_min=8, increment_max=12) for point in scale.points]
        scale.save()
        review = self._launch()
        self._assign_goals(review)
        self._self_review()
        self._manager_review(review)
        self._calibrate_approve_publish(review)
        hr_view = self.hr.call('get', reverse('manager-review-detail', args=[review.pk]))[1]['data']
        self.assertEqual((hr_view['rating_category']['label'], hr_view['rating_category']['increment_min']),
                         ('Exceeds Expectations', 8))
        mine = self.employee.call('get', reverse('my-review'))[1]['data']
        self.assertEqual(mine['rating_category'], {'value': 4, 'label': 'Exceeds Expectations'})
        self.assertFalse(any('increment_min' in point for point in mine['rating_scale']['points']))

    def test_calibration_refuses_an_invalid_increment_and_saves_nothing(self):
        review = self._launch()
        self._assign_goals(review)
        self._self_review()
        self._manager_review(review)
        url = reverse('calibrate-review', args=[review.pk])
        for field, value in (('hr_increment_percent', 'abc'), ('hr_increment_percent', '0'),
                             ('hr_increment_percent', '-5'), ('hr_increment_percent', '150'),
                             ('hr_increment_amount', 'ten thousand')):
            code, body = self.hr.call('post', url, {'mode': 'accept', field: value})
            self.assertEqual(code, 400, (field, value, body))
        review.refresh_from_db()
        self.assertEqual((review.status, review.hr_increment_percent, review.hr_calibrated_at),
                         ('hr_calibration', None, None))
        code, body = self.hr.call('post', url, {'mode': 'accept', 'hr_increment_percent': '12.5'})
        self.assertEqual(code, 200, body)
        review.refresh_from_db()
        self.assertEqual(review.hr_increment_percent, Decimal('12.50'))
