"""
The Workforce dashboard's recruitment pipeline and payroll steps read two existing endpoints that gained fields:
the recruitment funnel now returns the five pipeline stages and the published openings, and the payroll overview
returns the cycle's raw status and dates. The original fields must stay as they were.
"""
from __future__ import annotations

import datetime
import uuid

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tokens import RoleBasedRefreshToken
from apps.recruitment.models import Candidate, JobOpening

FUNNEL_URL = '/api/dashboard/hr/recruitment-funnel/'
PAYROLL_URL = '/api/dashboard/module/payroll-overview/'


def _login_as(client: APIClient, user):
    client.cookies['royal_access_token'] = str(RoleBasedRefreshToken.for_user(user).access_token)


def _candidate(status):
    return Candidate.objects.create(
        name='Synthetic Candidate', email=f'{uuid.uuid4().hex[:10]}@example.com', position_applied='Engineer', status=status,
    )


def _published_opening():
    from apps.accounts.models import OrgUnit, Position
    from apps.recruitment.models import JobRequisition
    from apps.recruitment.services_recruitment import seed_legacy_pipeline_template

    suffix = uuid.uuid4().hex[:8]
    position = Position.objects.create(title=f'Role {suffix}', org_unit=OrgUnit.objects.create(name=f'Unit {suffix}'))
    JobOpening.objects.create(
        requisition=JobRequisition.objects.create(position=position), title='Engineer',
        pipeline_template=seed_legacy_pipeline_template(), status=JobOpening.STATUS_PUBLISHED,
    )


class RecruitmentFunnelStagesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        _login_as(self.client, make_user('funnel-hr@example.com', role=make_role('funnel_hr', permission_codenames=['employees.view', 'recruitment.view'])))

    def test_each_candidate_counts_in_one_stage_and_rejected_only_in_applications(self):
        for status in [Candidate.STATUS_PENDING, Candidate.STATUS_SCREENING, Candidate.STATUS_INTERVIEW_SCHEDULED,
                       Candidate.STATUS_INTERVIEW_DONE, Candidate.STATUS_SELECTED, Candidate.STATUS_OFFER_SENT,
                       Candidate.STATUS_CONVERTED, Candidate.STATUS_REJECTED]:
            _candidate(status)
        _published_opening()

        data = self.client.get(FUNNEL_URL).data['data']

        self.assertEqual(
            {key: data[key] for key in ['applications', 'screening', 'interview', 'offer', 'hired', 'open_positions']},
            {'applications': 8, 'screening': 2, 'interview': 2, 'offer': 2, 'hired': 1, 'open_positions': 1},
        )
        # The original fields keep their meaning.
        self.assertEqual((data['interviews_scheduled'], data['interviewed'], data['selected'], data['onboarded']), (1, 1, 1, 1))

    def test_dashboard_access_without_recruitment_access_is_refused(self):
        client = APIClient()
        _login_as(client, make_user('funnel-viewer@example.com', role=make_role('funnel_viewer', permission_codenames=['employees.view'])))
        self.assertEqual(client.get(FUNNEL_URL).status_code, 403)

    def test_someone_without_employee_access_is_refused(self):
        client = APIClient()
        _login_as(client, make_user('funnel-employee@example.com', role=make_role('funnel_employee')))
        self.assertEqual(client.get(FUNNEL_URL).status_code, 403)


class PayrollOverviewCycleFieldsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.viewer = make_user('payroll-viewer@example.com', role=make_role('payroll_viewer', permission_codenames=['payroll.view']))
        _login_as(self.client, self.viewer)

    def test_without_a_cycle_the_fields_are_empty(self):
        data = self.client.get(PAYROLL_URL).data['data']
        self.assertEqual((data['cycle_status'], data['cycle_start'], data['cycle_end'], data['pay_date']), ('', '', '', ''))

    def test_returns_the_latest_cycle_status_and_dates(self):
        from apps.payroll.models import PayrollCycle

        PayrollCycle.objects.create(
            cycle_start=datetime.date(2026, 11, 1), cycle_end=datetime.date(2026, 11, 30), pay_date=datetime.date(2026, 12, 1), created_by=self.viewer, status=PayrollCycle.STATUS_PROCESSING,
        )
        data = self.client.get(PAYROLL_URL).data['data']
        self.assertEqual((data['cycle_status'], data['cycle_start'], data['cycle_end'], data['pay_date']), ('processing', '2026-11-01', '2026-11-30', '2026-12-01'))
