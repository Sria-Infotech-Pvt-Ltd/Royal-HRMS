"""Who sees an employee's separation request in their approval queue (?scope=team) and may open it.

The bug: an employee sent a separation and neither their manager nor HR saw it in My Approvals / Team Approvals. The queue
was only answered for separation.approve holders (anyone else got their OWN requests back), and a manager's scope was the
"Reporting Manager" field only, while the Manager stage's approver can come from the org chart. A stage's named approver may
decide it without separation.approve, so the queue and the detail page now include them too."""
import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.hrms.models import APPROVAL_PENDING, SEP_PENDING, SEP_STAGE_HR, SEP_STAGE_MANAGER, SeparationApprovalStage, SeparationRequest

TODAY = datetime.date.today()


class SeparationQueueTests(TestCase):
    def setUp(self):
        cache.clear()
        # A manager seat without separation.approve, and an HR on another branch than the employee.
        self.manager = make_user(
            'queue.manager@test.com', employee_id='EMPQ001', branch='Kondapur',
            role=make_role('queue_manager_seat', permission_codenames=['leave.approve'], can_manage_team=True),
        )
        self.hr = make_user(
            'queue.hr@test.com', employee_id='EMPQ002', branch='Madhapur',
            role=make_role('queue_hr_seat', permission_codenames=['separation.approve', 'separation.view']),
        )
        self.outsider = make_user(
            'queue.outsider@test.com', employee_id='EMPQ003', branch='Kondapur',
            role=make_role('queue_outsider_seat', permission_codenames=['leave.approve']),
        )
        # Reporting Manager left blank: the Manager stage's approver came from the org chart.
        self.employee = make_user('queue.leaver@test.com', employee_id='EMPQ004', branch='Kondapur')
        self.request_row = SeparationRequest.objects.create(
            employee=self.employee, separation_type='resignation', request_date=TODAY,
            proposed_last_working_day=TODAY + datetime.timedelta(days=30), request_number=70, status=SEP_PENDING,
        )
        SeparationApprovalStage.objects.create(
            request=self.request_row, stage=SEP_STAGE_MANAGER, sequence=1, approver=self.manager, status=APPROVAL_PENDING,
        )
        SeparationApprovalStage.objects.create(
            request=self.request_row, stage=SEP_STAGE_HR, sequence=2, approver=self.hr, status=APPROVAL_PENDING,
        )
        self.client = APIClient()
        self.queue_url = f"{reverse('separation-request-list')}?scope=team"
        self.detail_url = reverse('separation-request-detail', args=[self.request_row.id])

    def _queue_ids(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(self.queue_url)
        self.assertEqual(response.status_code, 200, response.json())
        return [row['id'] for row in response.json()['data']['results']]

    def test_the_named_manager_sees_it_without_separation_approve_and_can_decide_it(self):
        self.assertEqual(self._queue_ids(self.manager), [str(self.request_row.id)])
        detail = self.client.get(self.detail_url)
        self.assertEqual(detail.status_code, 200, detail.json())
        self.assertTrue(detail.json()['data']['approval_stages'][0]['can_action'])

    def test_the_named_hr_on_another_branch_sees_it_waiting_for_the_manager_first(self):
        self.assertEqual(self._queue_ids(self.hr), [str(self.request_row.id)])
        stages = self.client.get(self.detail_url).json()['data']['approval_stages']
        self.assertEqual([stage['can_action'] for stage in stages], [False, False])  # HR's turn comes after the manager

    def test_someone_not_named_and_without_the_permission_sees_nothing(self):
        self.assertEqual(self._queue_ids(self.outsider), [])
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)

    def test_the_queue_never_holds_the_persons_own_request(self):
        # It used to answer a non-approver with their own requests, which then showed as "waiting for me".
        self.assertEqual(self._queue_ids(self.employee), [])

    def test_a_request_with_both_stages_naming_the_same_person_is_listed_once(self):
        SeparationApprovalStage.objects.filter(request=self.request_row, stage=SEP_STAGE_HR).update(approver=self.manager)
        self.assertEqual(self._queue_ids(self.manager), [str(self.request_row.id)])
