"""Tasks created in Project Budgeting: they arrive inside their assignment, are kept as last sent, and show in Work Status."""
from __future__ import annotations

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.hrms.models import ProjectAssignment, ProjectSyncLog, ProjectTask
from apps.hrms.tests_project_assignments import RAW_KEY, PushTestCase, _row

CODE = 'EMP00031'
OPEN_ENDED = {'assignment_start_date': '2026-04-01', 'assignment_end_date': None}


def _task(task_id, **overrides) -> dict:
    return {'task_id': task_id, 'task_name': f'Task {task_id}', 'task_status': 'in_progress', 'task_status_display': 'In Progress',
            'progress_percent': 40, 'due_date': '2027-01-15', **overrides}


class ProjectTaskPushTests(PushTestCase):
    def setUp(self):
        super().setUp()
        self.employee = make_user('task-emp@test.com', role=make_role('task_plain'), employee_id=CODE, branch=TEST_BRANCH_NAME)

    def push_tasks(self, *tasks, **row):
        response = self.push(CODE, [_row(1, tasks=list(tasks), **{**OPEN_ENDED, **row})])
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def shown(self):
        client = APIClient()
        client.force_authenticate(self.employee)
        return client.get(reverse('my-work-status')).data['data']['current'][0]['tasks']

    def names(self):
        return [task['task_name'] for task in self.shown()]

    def test_a_new_task_reaches_the_employees_work_status(self):
        self.push(CODE, [_row(1, **OPEN_ENDED)])
        self.assertEqual(self.shown(), [])
        answer = self.push_tasks(_task(88, task_name='Build the login page'))
        self.assertEqual((answer['tasks'], answer['changed'], answer['is_matched']), (1, 1, True))
        self.assertEqual(self.shown(), [{
            'task_id': '88', 'task_name': 'Build the login page', 'task_description': '', 'task_status': 'in_progress', 'task_status_display': 'In Progress',
            'progress_percent': 40, 'due_date': '2027-01-15',
        }])

    def test_only_the_name_and_id_are_needed_and_the_id_may_be_a_code(self):
        self.push_tasks({'task_id': 'TSK-7', 'task_name': 'Write tests'})
        self.assertEqual(self.shown(), [{
            'task_id': 'TSK-7', 'task_name': 'Write tests', 'task_description': '', 'task_status': '', 'task_status_display': '', 'progress_percent': None, 'due_date': None}])

    def test_resending_changes_nothing_and_a_real_change_is_kept_in_the_history(self):
        self.push_tasks(_task(88))
        assignment = ProjectAssignment.objects.get(assignment_id=1)
        self.assertEqual(self.push_tasks(_task(88))['changed'], 0)
        self.assertEqual(assignment.events.count(), 1)
        self.push_tasks(_task(88, progress_percent='62.5', task_status='completed', task_status_display='Completed'))
        self.assertEqual(self.shown()[0]['progress_percent'], 62.5)
        self.assertEqual(assignment.events.first().changes, {
            'task 88': ['Task 88 · In Progress · 40% · due 2027-01-15', 'Task 88 · Completed · 62.5% · due 2027-01-15']})

    def test_descriptions_and_project_details_are_shown(self):
        self.push_tasks(_task(88, task_description='Use the new design.\nCover the error cases.'), project_description='Portal for the client.')
        client = APIClient()
        client.force_authenticate(self.employee)
        shown = client.get(reverse('my-work-status')).data['data']['current'][0]
        self.assertEqual((shown['project_description'], shown['project_status_display']), ('Portal for the client.', 'Development In Progress'))
        self.assertEqual((shown['project_start_date'], shown['project_end_date']), ('2026-10-01', '2026-12-31'))
        self.assertEqual(shown['tasks'][0]['task_description'], 'Use the new design.\nCover the error cases.')

    def test_a_changed_description_is_kept_in_the_history_without_long_copies(self):
        self.push_tasks(_task(88, task_description='Old'), project_description='x' * 5000)
        self.push_tasks(_task(88, task_description='New'), project_description=None)
        latest = ProjectAssignment.objects.get(assignment_id=1).events.first().changes
        self.assertEqual(latest['project_description'], ['x' * 200 + '…', ''])
        self.assertEqual(latest['task 88'], ['Task 88 · In Progress · 40% · due 2027-01-15', 'Task 88 · In Progress · 40% · due 2027-01-15 · new description'])
        self.assertEqual(self.push_tasks(_task(88, task_description='New'), project_description='')['changed'], 0)

    def test_a_list_without_tasks_leaves_them_alone_and_an_empty_one_clears_them(self):
        self.push_tasks(_task(88))
        self.push(CODE, [_row(1, **OPEN_ENDED)])
        self.push(CODE, [_row(1, tasks=None, **OPEN_ENDED)])
        self.assertEqual(self.names(), ['Task 88'])
        self.push_tasks()
        self.assertEqual(self.names(), [])
        self.assertTrue(ProjectTask.objects.get(task_id='88').is_removed)   # hidden, not deleted
        self.push_tasks(_task(88))
        self.assertEqual(self.names(), ['Task 88'])

    def test_open_tasks_come_first_by_due_date(self):
        self.push_tasks(_task(1, task_status='completed', due_date='2026-12-01'), _task(2, due_date=None), _task(3, due_date='2027-02-01'), _task(4))
        self.assertEqual(self.names(), ['Task 4', 'Task 3', 'Task 2', 'Task 1'])

    def test_an_older_copy_does_not_bring_back_old_tasks(self):
        self.push_tasks(_task(88, task_name='New name'), updated_at='2026-12-28T10:00:00Z')
        self.push_tasks(_task(88, task_name='Old name'), updated_at='2026-12-28T09:00:00Z')
        self.assertEqual(self.names(), ['New name'])

    def test_a_shared_task_is_kept_for_each_person(self):
        self.push_tasks(_task(88))
        self.push('EMP00032', [_row(2, tasks=[_task(88, progress_percent=90)], **OPEN_ENDED)])
        self.assertEqual(ProjectTask.objects.filter(task_id='88').count(), 2)
        self.assertEqual(self.shown()[0]['progress_percent'], 40)

    def test_a_wrong_task_is_refused_with_the_reason_and_nothing_is_stored(self):
        for wrong, reason in (({'task_id': 5}, 'task_name'), (_task(5, progress_percent=140), 'progress_percent'), (_task(5, due_date='15/01/2027'), 'due_date')):
            response = self.push(CODE, [_row(1, tasks=[_task(4), wrong], **OPEN_ENDED)])
            self.assertEqual(response.status_code, 400)
            self.assertIn(reason, response.data['message'])
        self.assertEqual((ProjectAssignment.objects.count(), ProjectTask.objects.count()), (0, 0))

    def test_an_unknown_event_says_that_nothing_was_stored(self):
        body = {'event': 'task.created', 'employee_id': CODE, 'projects': [_row(1, tasks=[_task(88)])]}
        with self.assertLogs('apps.hrms.views.project_assignments', 'WARNING'):
            response = self.client.post(self.url, body, format='json', HTTP_X_API_KEY=RAW_KEY)
        self.assertEqual(response.status_code, 200)
        self.assertIn('employee.projects_changed', response.data['message'])
        self.assertFalse(ProjectTask.objects.exists() or ProjectSyncLog.objects.exists())

    def test_more_assignments_do_not_mean_more_queries(self):
        def queries(count):
            self.push(CODE, [_row(n, tasks=[_task(n)], allocation_percent=10, **OPEN_ENDED) for n in range(1, count + 1)])
            with CaptureQueriesContext(connection) as captured:
                self.shown()
            return len(captured)
        self.assertEqual(queries(1), queries(5))
