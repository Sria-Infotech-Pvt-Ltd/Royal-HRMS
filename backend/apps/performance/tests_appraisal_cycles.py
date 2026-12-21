"""Appraisal cycles: date validation, who may create them, closed cycles, launching (once per employee), eligibility,
and several active cycles without anyone getting two open appraisals."""
import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.performance.appraisal_test_support import ApiActor, make_cycle, make_people
from apps.performance.models import PerformanceReview, ReviewCycle
from apps.performance.services_appraisal_cycle import launch


class ReviewCycleValidationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        role = make_role('perf_admin_test', permission_codenames=['performance.manage_cycles'])
        self.admin = make_user('perfadmin@test.com', role=role, password='TestPass123!')
        self.client.force_authenticate(user=self.admin)

    def _payload(self, **overrides):
        payload = {
            'name': 'Q4 2026',
            'period_start': '2026-10-01', 'period_end': '2026-12-31',
            'self_review_due': '2026-12-15', 'manager_review_due': '2026-12-20',
        }
        payload.update(overrides)
        return payload

    def test_valid_cycle_created_as_draft(self):
        resp = self.client.post(reverse('review-cycle-list'), self._payload(), format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['status'], 'draft')

    def test_period_end_before_start_rejected(self):
        resp = self.client.post(reverse('review-cycle-list'), self._payload(
            period_start='2026-12-31', period_end='2026-10-01',
        ), format='json')
        self.assertEqual(resp.status_code, 400)

    def test_period_end_equal_to_start_rejected(self):
        resp = self.client.post(reverse('review-cycle-list'), self._payload(
            period_start='2026-10-01', period_end='2026-10-01',
        ), format='json')
        self.assertEqual(resp.status_code, 400)

    def test_self_review_due_after_period_end_rejected(self):
        resp = self.client.post(reverse('review-cycle-list'), self._payload(
            self_review_due='2027-01-15',
        ), format='json')
        self.assertEqual(resp.status_code, 400)

    def test_manager_review_due_before_self_review_due_rejected(self):
        resp = self.client.post(reverse('review-cycle-list'), self._payload(
            self_review_due='2026-12-15', manager_review_due='2026-12-10',
        ), format='json')
        self.assertEqual(resp.status_code, 400)

    def test_hr_and_publication_dates_must_follow_the_manager_review(self):
        for overrides in ({'hr_calibration_due': '2026-12-18'}, {'publication_date': '2026-12-19'}):
            resp = self.client.post(reverse('review-cycle-list'), self._payload(**overrides), format='json')
            self.assertEqual(resp.status_code, 400, overrides)

    def test_create_denied_without_permission(self):
        no_perm = make_user('noperm_perf@test.com', role=make_role('employee_perf_test'), password='TestPass123!')
        self.client.force_authenticate(user=no_perm)
        resp = self.client.post(reverse('review-cycle-list'), self._payload(), format='json')
        self.assertEqual(resp.status_code, 403)

    def test_invalid_status_transition_rejected(self):
        cycle = ReviewCycle.objects.create(
            name='Q1 2027', period_start=datetime.date(2027, 1, 1), period_end=datetime.date(2027, 3, 31),
            self_review_due=datetime.date(2027, 3, 15), manager_review_due=datetime.date(2027, 3, 20),
            status='draft', created_by=self.admin,
        )
        resp = self.client.patch(reverse('review-cycle-detail', args=[cycle.id]), {'status': 'bogus'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_closed_cycle_cannot_be_changed_or_launched(self):
        cycle = ReviewCycle.objects.create(
            name='Old', period_start=datetime.date(2025, 1, 1), period_end=datetime.date(2025, 3, 31),
            self_review_due=datetime.date(2025, 3, 15), manager_review_due=datetime.date(2025, 3, 20),
            status='closed', created_by=self.admin,
        )
        resp = self.client.patch(reverse('review-cycle-detail', args=[cycle.id]), {'name': 'New'}, format='json')
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(self.client.post(reverse('review-cycle-launch', args=[cycle.id])).status_code, 409)


class CycleLaunchAndEligibilityTests(TestCase):
    """Several cycles may be active at once, but nobody gets two unfinished appraisals; launching is idempotent; only
    eligible employees are added."""

    def setUp(self):
        cache.clear()
        self.people = make_people('launch')
        self.hr = ApiActor(self.people.hr)

    def test_launch_adds_each_eligible_employee_once(self):
        cycle = make_cycle(self.people.hr)
        self.assertEqual(self.hr.call('post', reverse('review-cycle-launch', args=[cycle.id]))[1]['data']['added'], 1)
        self.assertEqual(self.hr.call('post', reverse('review-cycle-launch', args=[cycle.id]))[1]['data']['added'], 0)
        self.assertEqual(PerformanceReview.objects.filter(cycle=cycle).count(), 1)

    def test_people_joining_after_the_period_are_left_out(self):
        self.people.employee.date_of_joining = datetime.date(2027, 6, 1)
        self.people.employee.save(update_fields=['date_of_joining'])
        cycle = make_cycle(self.people.hr)
        preview = self.hr.call('get', reverse('review-cycle-preview', args=[cycle.id]))[1]['data']
        self.assertEqual(preview['eligible_count'], 0)

    def test_second_active_cycle_leaves_out_people_with_an_open_appraisal(self):
        first = make_cycle(self.people.hr, name='Annual', status='active')
        launch(first, self.people.hr)
        second = make_cycle(self.people.hr, name='Special', cycle_type='special')
        preview = self.hr.call('get', reverse('review-cycle-preview', args=[second.id]))[1]['data']
        self.assertEqual((preview['eligible_count'], [row['cycle'] for row in preview['conflicts']]), (0, ['Annual']))
        code, body = self.hr.call('post', reverse('review-cycle-launch', args=[second.id]))
        self.assertEqual((code, body['data']['status'], body['data']['added']), (200, 'active', 0))
