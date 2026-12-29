"""The Tasks list of Work Status (services_work_tasks): what Project Budgeting's own task object becomes, and who may read it."""
from __future__ import annotations

from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.accounts.models import AuditLog
from apps.hrms.models import ProjectAssignment, ProjectSyncLog, ProjectTask
from apps.hrms.services_project_sync import MSG_OTHER_ASSIGNEE
from apps.hrms.tests_project_assignments import PushTestCase, _row

CODE = 'EMP00041'
# The shape of a task in Project Budgeting's own API answer (made-up person).
BUDGETING_TASK = {
    'id': 8, 'title': 'Create', 'description': 'create a task and testing',
    'assignee_name': 'Test Person', 'assignee_code': CODE, 'time_tracked': False,
}


def _day(offset: int) -> str:
    return (timezone.localdate() + timedelta(days=offset)).isoformat()


def _task(task_id, **overrides) -> dict:
    return {'task_id': task_id, 'task_name': f'Task {task_id}', 'task_status': 'in_progress', 'due_date': _day(5), **overrides}


class WorkTasksTestCase(PushTestCase):
    def setUp(self):
        super().setUp()
        self.manager = make_user('wt-mgr@test.com', role=make_role('wt_manager', can_manage_team=True), employee_id='EMP00042', branch=TEST_BRANCH_NAME)
        self.employee = make_user('wt-emp@test.com', role=make_role('wt_plain'), employee_id=CODE, branch=TEST_BRANCH_NAME, reporting_manager=self.manager)

    def send(self, *tasks, assignment_id=1, **row):
        response = self.push(CODE, [_row(assignment_id, tasks=list(tasks), **{'assignment_start_date': '2026-04-01', 'assignment_end_date': None, **row})])
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def ask(self, viewer=None, code=None, **params):
        client = APIClient()
        client.force_authenticate(viewer or self.employee)
        return client.get(reverse('employee-work-tasks', args=[code]) if code else reverse('my-work-tasks'), params)

    def names(self, **params):
        return [task['task_name'] for task in self.ask(**params).data['data']['results']]


class BudgetingTaskShapeTests(WorkTasksTestCase):
    def test_a_task_sent_the_way_budgeting_stores_it_is_shown_with_its_description(self):
        answer = self.send(BUDGETING_TASK)
        self.assertEqual((answer['tasks'], answer['tasks_skipped']), (1, 0))
        shown = self.ask().data['data']['results']
        self.assertEqual(shown, [{
            'assignment_id': 1, 'task_id': '8', 'task_name': 'Create', 'task_description': 'create a task and testing', 'task_status': '', 'task_status_display': '',
            'progress_percent': None, 'due_date': None, 'is_overdue': False, 'project_name': 'Sample Client Website', 'project_code': '',
            'milestone_name': 'Phase 1', 'assignment_end_date': None, 'is_assignment_current': True,
        }])

    def test_our_names_win_when_both_are_sent(self):
        self.send({**BUDGETING_TASK, 'task_id': 'TSK-8', 'task_name': 'Create the page', 'status': 'planned', 'status_display': 'Planned'})
        task = ProjectTask.objects.get()
        self.assertEqual((task.task_id, task.task_name, task.task_status, task.task_status_display), ('TSK-8', 'Create the page', 'planned', 'Planned'))

    def test_a_task_without_a_name_is_still_refused(self):
        for wrong in ({'id': 8}, {'id': 8, 'title': ''}, {'title': 'Create'}, 'Create'):
            self.assertEqual(self.push(CODE, [_row(1, tasks=[wrong])]).status_code, 400, wrong)
        self.assertFalse(ProjectTask.objects.exists())

    def test_somebody_elses_task_is_not_stored_and_the_answer_says_so(self):
        answer = self.send(BUDGETING_TASK, {**BUDGETING_TASK, 'id': 9, 'title': 'Not mine', 'assignee_code': 'EMP00099'})
        self.assertEqual((answer['tasks'], answer['tasks_skipped']), (1, 1))
        self.assertEqual(self.names(view='all'), ['Create'])
        self.assertEqual(ProjectSyncLog.objects.first().message, MSG_OTHER_ASSIGNEE)
        self.assertEqual(AuditLog.objects.filter(action='external_project_assignments_push').first().changes['tasks_skipped'], 1)


class WorkTaskListTests(WorkTasksTestCase):
    def setUp(self):
        super().setUp()
        self.send(
            _task(1, due_date=_day(9)), _task(2, due_date=_day(-2), task_description='Fix the login error'), _task(3, due_date=None),
            _task(4, task_status='completed', due_date=_day(-9)), _task(5, due_date=_day(0)),
        )

    def test_each_view_and_its_count(self):
        self.assertEqual(self.names(), ['Task 2', 'Task 5', 'Task 1', 'Task 3'])
        self.assertEqual(self.names(view='overdue'), ['Task 2'])   # due today is not late yet
        self.assertEqual(self.names(view='completed'), ['Task 4'])
        self.assertEqual(self.names(view='all'), ['Task 2', 'Task 5', 'Task 1', 'Task 3', 'Task 4'])
        self.assertEqual(self.ask().data['data']['counts'], {'open': 4, 'overdue': 1, 'completed': 1, 'all': 5})
        self.assertEqual([task['is_overdue'] for task in self.ask(view='all').data['data']['results']], [True, False, False, False, False])

    def test_tasks_of_an_ended_assignment_stay_on_the_list(self):
        self.send(_task(1), assignment_status='completed', assignment_end_date='2026-04-30', updated_at='2027-12-01T00:00:00Z')
        shown = self.ask().data['data']['results']
        self.assertEqual([task['task_name'] for task in shown], ['Task 1'])
        self.assertEqual((shown[0]['is_assignment_current'], shown[0]['assignment_end_date']), (False, '2026-04-30'))

    def test_a_project_the_person_was_taken_off_is_no_open_work(self):
        self.push(CODE, [])
        self.assertEqual(ProjectAssignment.objects.get().assignment_status, 'removed')
        self.assertEqual((self.names(), self.names(view='overdue')), ([], []))
        self.assertEqual(self.ask().data['data']['counts'], {'open': 0, 'overdue': 0, 'completed': 1, 'all': 5})

    def test_search_covers_name_description_project_and_id(self):
        self.assertEqual(self.names(search='LOGIN'), ['Task 2'])
        self.assertEqual(self.names(search='sample client', view='completed'), ['Task 4'])
        self.assertEqual(self.names(search='3'), ['Task 3'])
        self.assertEqual(self.names(search="%' OR 1=1 --"), [])

    def test_unknown_views_and_long_searches_are_refused(self):
        self.assertEqual(self.ask(view='secret').status_code, 400)
        self.assertEqual(self.ask(search='x' * 101).status_code, 400)

    def test_it_is_paginated_and_a_longer_list_needs_no_more_queries(self):
        page = self.ask(view='all', page=2, page_size=2).data['data']
        self.assertEqual((page['count'], page['total_pages'], [task['task_name'] for task in page['results']]), (5, 3, ['Task 1', 'Task 3']))

        def queries(size):
            with CaptureQueriesContext(connection) as captured:
                self.ask(view='all', page_size=size)
            return len(captured)
        self.assertEqual(queries(1), queries(5))


class WorkTaskAccessTests(WorkTasksTestCase):
    def setUp(self):
        super().setUp()
        self.send(_task(1))

    def test_no_login_is_refused(self):
        for url in (reverse('my-work-tasks'), reverse('employee-work-tasks', args=[CODE])):
            self.assertEqual(APIClient().get(url).status_code, 401)

    def test_the_employee_their_manager_and_hr_can_read_them(self):
        hr = make_user('wt-hr@test.com', role=make_role('wt_hr', permission_codenames=['employees.view']), employee_id='EMP00043', branch=TEST_BRANCH_NAME)
        for viewer in (self.employee, self.manager, hr):
            self.assertEqual(self.names(viewer=viewer, code=CODE), ['Task 1'], viewer.email)

    def test_a_colleague_another_manager_and_hr_of_another_branch_cannot(self):
        others = (
            make_user('wt-peer@test.com', role=make_role('wt_peer'), employee_id='EMP00044', branch=TEST_BRANCH_NAME),
            make_user('wt-mgr2@test.com', role=make_role('wt_manager2', can_manage_team=True), employee_id='EMP00045', branch=TEST_BRANCH_NAME),
            make_user('wt-hr2@test.com', role=make_role('wt_hr2', permission_codenames=['employees.view']), employee_id='EMP00046', branch='Another Test Branch'),
        )
        unknown = self.ask(viewer=others[0], code='NOBODY')
        for viewer in others:
            answer = self.ask(viewer=viewer, code=CODE)
            self.assertEqual((answer.status_code, answer.data['message']), (404, unknown.data['message']), viewer.email)

    def test_my_tasks_are_never_somebody_elses(self):
        peer = make_user('wt-peer2@test.com', role=make_role('wt_peer3'), employee_id='EMP00047', branch=TEST_BRANCH_NAME)
        self.assertEqual(self.ask(viewer=peer, employee_id=CODE).data['data']['results'], [])
