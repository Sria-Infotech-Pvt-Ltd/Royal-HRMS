"""
Assessments list — per-row counts and section breakdowns come from the list
view's prefetches instead of one query per assessment / section / item /
completed candidate. Output must equal the serializer's own per-object
queries, and the query count must not grow with the number of assessments.
"""
from __future__ import annotations

import json
from datetime import timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import User
from apps.accounts.tests import _login
from apps.assessments.models import (
    Assessment, AssessmentItem, AssessmentSection, AssessmentSettings, CandidateAssignment, CandidateResponse,
)
from apps.assessments.serializers import AssessmentSerializer


def _data_queries(ctx) -> int:
    """Captured statements other than django-tenants' per-cursor `SET search_path`
    (how often that runs depends on cursor reuse, not on the code under test)."""
    return sum(1 for q in ctx.captured_queries if not q['sql'].lstrip().upper().startswith('SET '))


class AssessmentListEfficiencyTests(TestCase):
    def setUp(self):
        role = make_role('ale_hr', permission_codenames=['assessments.view', 'employees.view'])
        self.hr = make_user('ale.hr@test.com', role=role, employee_id='ALEH')
        emp_role = make_role('ale_emp', permission_codenames=['attendance.view'])
        self.emps = [make_user(f'ale.e{i}@test.com', role=emp_role, employee_id=f'ALE{i}',
                               full_name=f'ALE Emp {i}') for i in range(6)]
        self.client = APIClient()
        _login(self.client, self.hr.email)
        self.n = 0

    def _seed(self, count):
        for _ in range(count):
            self.n += 1
            a = Assessment.objects.create(title=f'Assessment {self.n}', created_by=self.hr,
                                          pass_percentage=50 + self.n % 4 * 10)
            Assessment.objects.filter(pk=a.pk).update(created_at=timezone.now() - timedelta(hours=self.n))
            sections = [AssessmentSection.objects.create(assessment=a, title=f'S{i}', order=i, score=10)
                        for i in range(2)]
            items = [AssessmentItem.objects.create(
                assessment=a, section=sections[i % 2] if i != 3 else None,
                item_type='quiz' if i != 4 else 'video', title=f'I{i}', order=i, question='Q',
                option_a='a', option_b='b', correct_option='a' if i != 4 else '',
                video_url='' if i != 4 else 'https://youtu.be/abc') for i in range(5)]
            for j, emp in enumerate(self.emps[:4]):
                status = ('pending', 'in_progress', 'complete', 'complete')[(self.n + j) % 4]
                ca = CandidateAssignment.objects.create(
                    employee=emp, assessment=a, assigned_by=self.hr, status=status,
                    score=3 if status == 'complete' else 0, max_score=4 if status == 'complete' else 0)
                CandidateAssignment.objects.filter(pk=ca.pk).update(
                    created_at=timezone.now() - timedelta(minutes=self.n * 10 + j))
                if status == 'complete':
                    for k, item in enumerate(items[:4]):
                        CandidateResponse.objects.create(assignment=ca, item=item, selected_option='a',
                                                         is_correct=k != (self.n % 4))
        User.objects.filter(pk__in=[e.pk for e in self.emps]).update(assessment_status=User.ASSESSMENT_COMPLETE)

    def _get(self, **params):
        self.client.get(reverse('assessment-list'), {'page_size': 50, **params})   # warm-up (settings row)
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(reverse('assessment-list'), {'page_size': 50, **params})
        self.assertEqual(resp.status_code, 200)
        return resp.data['data'], _data_queries(ctx)

    def test_rows_equal_the_per_object_serializer_output(self):
        self._seed(6)
        data, _ = self._get()
        ctx = {'settings': AssessmentSettings.load()}
        expected = [AssessmentSerializer(Assessment.objects.get(pk=row['id']), context=ctx).data
                    for row in data['results']]
        self.assertEqual(json.loads(json.dumps(data['results'], default=str)),
                         json.loads(json.dumps(expected, default=str)))
        self.assertEqual([r['id'] for r in data['results']],
                         [str(pk) for pk in Assessment.objects.order_by('-created_at').values_list('pk', flat=True)])
        self.assertTrue(any(c['sections_breakdown'] for r in data['results'] for c in r['candidates']))

    def test_query_count_does_not_grow_with_assessments(self):
        self._seed(2)
        _, small = self._get()
        self._seed(10)
        data, large = self._get()
        self.assertEqual(data['count'], 12)
        self.assertEqual(large, small)
        self.assertLessEqual(large, 10)

    def test_active_only_filter_and_pagination_unchanged(self):
        self._seed(5)
        Assessment.objects.filter(title='Assessment 2').update(is_active=False)
        data, _ = self._get(active_only='1', page_size=2, page=2)
        self.assertEqual(data['count'], 4)
        self.assertEqual(len(data['results']), 2)
