"""HR "Start appraisal": reviews are opened up front for everyone, some branches or chosen employees, safely and only once."""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.performance.models import CYCLE_ACTIVE, CYCLE_DRAFT, PerformanceReview, ReviewCycle


def _cycle(status=CYCLE_ACTIVE) -> ReviewCycle:
    return ReviewCycle.objects.create(
        name='Q4 2026', period_start=datetime.date(2026, 10, 1), period_end=datetime.date(2026, 12, 31),
        self_review_due=datetime.date(2026, 12, 15), manager_review_due=datetime.date(2026, 12, 20), status=status,
    )


class StartAppraisalTests(TestCase):
    def setUp(self):
        cache.clear()
        role = make_role('perf_start_admin', permission_codenames=['performance.manage_cycles'])
        self.admin = make_user('start_admin@test.com', role=role, employee_id='A001', branch='HQ')
        self.boss = make_user('start_boss@test.com', employee_id='B001', branch='HQ', reporting_approver=self.admin)
        self.asha = make_user('start_asha@test.com', employee_id='E001', branch='HQ', reporting_manager=self.boss)
        self.ravi = make_user('start_ravi@test.com', employee_id='E002', branch='Pune', reporting_manager=self.boss)
        self.orphan = make_user('start_orphan@test.com', employee_id='E003', branch='Pune')           # no manager of any kind
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.cycle = _cycle()
        self.url = reverse('review-cycle-start', args=[self.cycle.pk])

    def post(self, body, client=None):
        return (client or self.client).post(self.url, body, format='json')

    def test_a_user_without_the_permission_is_refused(self):
        other = APIClient()
        other.force_authenticate(self.asha)
        self.assertEqual(self.post({'mode': 'all'}, other).status_code, 403)
        self.assertEqual(PerformanceReview.objects.count(), 0)

    def test_only_the_active_cycle_can_be_started(self):
        draft = _cycle(CYCLE_DRAFT)
        response = self.client.post(reverse('review-cycle-start', args=[draft.pk]), {'mode': 'all'}, format='json')
        self.assertEqual(response.status_code, 409)

    def test_a_preview_changes_nothing_and_warns_about_people_without_a_manager(self):
        data = self.post({'mode': 'all', 'dry_run': True}).data['data']
        self.assertEqual((data['in_scope'], data['to_create'], data['already_started']), (5, 5, 0))
        self.assertEqual(data['without_manager_count'], 2)       # the admin (top of the line) and the orphan
        self.assertEqual(sorted(p['employee_id'] for p in data['without_manager']), ['A001', 'E003'])
        self.assertEqual({b['name']: b['count'] for b in data['branches']}, {'HQ': 3, 'Pune': 2})
        self.assertEqual(PerformanceReview.objects.count(), 0)

    def test_starting_for_everyone_creates_one_review_each_with_the_manager_filled_in(self):
        response = self.post({'mode': 'all'})
        self.assertEqual((response.status_code, response.data['data']['created']), (201, 5))
        self.assertEqual(PerformanceReview.objects.get(employee=self.asha).manager, self.boss)
        self.assertEqual(PerformanceReview.objects.get(employee=self.boss).manager, self.admin)     # falls back to the approver
        self.assertIsNone(PerformanceReview.objects.get(employee=self.orphan).manager)

    def test_starting_twice_adds_nothing_and_leaves_existing_reviews_alone(self):
        PerformanceReview.objects.create(employee=self.asha, cycle=self.cycle, manager=self.admin, key_strengths='mine')
        self.post({'mode': 'all'})
        again = self.post({'mode': 'all'})
        self.assertEqual((again.status_code, again.data['data']['created'], again.data['data']['already_started']), (200, 0, 5))
        self.assertEqual(PerformanceReview.objects.filter(cycle=self.cycle).count(), 5)
        kept = PerformanceReview.objects.get(employee=self.asha)
        self.assertEqual((kept.manager, kept.key_strengths), (self.admin, 'mine'))

    def test_a_branch_scope_only_starts_that_branch(self):
        self.post({'mode': 'branch', 'branches': ['Pune']})
        self.assertEqual(set(PerformanceReview.objects.values_list('employee__employee_id', flat=True)), {'E002', 'E003'})

    def test_a_chosen_list_only_starts_those_people(self):
        self.post({'mode': 'employees', 'employee_ids': [str(self.asha.pk)]})
        self.assertEqual(list(PerformanceReview.objects.values_list('employee__employee_id', flat=True)), ['E001'])

    def test_people_who_cannot_be_appraised_are_left_out(self):
        make_user('start_gone@test.com', employee_id='E004', is_active=False)
        make_user('start_nocode@test.com', employee_id='')
        make_user('start_late@test.com', employee_id='E005', date_of_joining=datetime.date(2027, 2, 1))
        data = self.post({'mode': 'all', 'dry_run': True}).data['data']
        self.assertEqual((data['in_scope'], data['to_create'], data['not_joined_yet']), (6, 5, 1))

    def test_a_bad_request_is_refused(self):
        self.assertEqual(self.post({'mode': 'branch'}).status_code, 400)
        self.assertEqual(self.post({'mode': 'employees', 'employee_ids': ['nope']}).status_code, 400)
        self.assertEqual(self.post({'mode': 'everyone'}).status_code, 400)

    def test_who_started_what_is_recorded(self):
        self.post({'mode': 'branch', 'branches': ['HQ']})
        entry = AuditLog.objects.get(action='appraisal_started')
        self.assertEqual((entry.user, entry.changes['created'], entry.changes['mode']), (self.admin, 3, 'branch'))
