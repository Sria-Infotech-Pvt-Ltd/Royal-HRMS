"""
The task list of Work Status: every task Project Budgeting sent for one employee, across all their projects.

A task stays in this list after the assignment's period has ended. Project Budgeting marks an assignment completed once its end
date has passed, also while tasks in it are still in progress, and those tasks would otherwise be missing from the employee's
screen. Only a project the employee was taken off ("removed") no longer counts as open work.
"""
from __future__ import annotations

from datetime import date

from django.db.models import Case, Count, F, IntegerField, Q, QuerySet, Value, When

from apps.hrms.models import ProjectTask
from apps.hrms.services_project_assignments import STATUS_REMOVED
from apps.hrms.services_project_tasks import TASK_COMPLETED, task_dict
from apps.hrms.services_work_status import is_current

TASK_VIEWS = ('open', 'overdue', 'completed', 'all')
MAX_SEARCH_LENGTH = 100

_COMPLETED = Q(task_status=TASK_COMPLETED)
_OPEN = ~_COMPLETED & ~Q(assignment__assignment_status=STATUS_REMOVED)


def _conditions(today: date) -> dict[str, Q]:
    return {'open': _OPEN, 'overdue': _OPEN & Q(due_date__lt=today), 'completed': _COMPLETED, 'all': Q()}


def _tasks_of(employee_code: str) -> QuerySet[ProjectTask]:
    return ProjectTask.objects.filter(assignment__employee_code=employee_code, is_removed=False)


def employee_tasks(employee_code: str, today: date, *, view: str, search: str = '') -> QuerySet[ProjectTask]:
    """One of TASK_VIEWS, open tasks first and the earliest due date on top."""
    tasks = _tasks_of(employee_code).filter(_conditions(today)[view])
    if search:
        tasks = tasks.filter(
            Q(task_name__icontains=search) | Q(task_description__icontains=search) | Q(assignment__project_name__icontains=search) | Q(task_id=search)
        )
    is_closed = Case(When(_OPEN, then=Value(0)), default=Value(1), output_field=IntegerField())
    return tasks.select_related('assignment').order_by(is_closed, F('due_date').asc(nulls_last=True), 'task_name', 'id')


def task_counts(employee_code: str, today: date) -> dict[str, int]:
    """How many tasks each view holds, whatever is being searched for."""
    return _tasks_of(employee_code).aggregate(**{view: Count('pk', filter=condition or None) for view, condition in _conditions(today).items()})


def work_task_dict(task: ProjectTask, today: date) -> dict:
    assignment = task.assignment
    is_open = task.task_status != TASK_COMPLETED and assignment.assignment_status != STATUS_REMOVED
    return {
        **task_dict(task),
        'assignment_id':         assignment.assignment_id,
        'is_overdue':            is_open and task.due_date is not None and task.due_date < today,
        'project_name':          assignment.project_name,
        'project_code':          assignment.project_code,
        'milestone_name':        assignment.milestone_name,
        'assignment_end_date':   assignment.assignment_end_date.isoformat() if assignment.assignment_end_date else None,
        'is_assignment_current': is_current(assignment, today),
    }
