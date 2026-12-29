"""
The tasks inside one project assignment, kept the way Project Budgeting last sent them. Called for every assignment row by
services_project_assignments, so a push, a pull and the scheduled check all behave the same.

`tasks` on a row is the COMPLETE list for that assignment. A row without `tasks` says nothing about them, so what is stored
stays; an empty list means there are none. A task that is no longer sent is hidden, not deleted.
"""
from __future__ import annotations

from datetime import date

from apps.hrms.models import ProjectAssignment, ProjectTask

TASK_COMPLETED = 'completed'

_FIELDS = ('task_name', 'task_description', 'task_status', 'task_status_display', 'progress_percent', 'due_date')


def own_tasks(row: dict, employee_code: str) -> tuple[dict, int]:
    """The assignment row with only this employee's tasks, and how many were left out because they name another assignee."""
    tasks = row.get('tasks')
    if not tasks:
        return row, 0
    own = [task for task in tasks if (task.get('assignee_code') or '').strip() in ('', employee_code)]
    return {**row, 'tasks': own}, len(tasks) - len(own)


def _summary(task: ProjectTask) -> str:
    """One line for the change history, e.g. "Login page · In progress · 40% · due 2026-12-30"."""
    progress = f'{progress_number(task)}%' if task.progress_percent is not None else ''
    due = f'due {task.due_date.isoformat()}' if task.due_date else ''
    return ' · '.join(part for part in (task.task_name, task.task_status_display or task.task_status, progress, due) if part)


def progress_number(task: ProjectTask) -> int | float | None:
    """40 rather than 40.00, but 37.5 stays 37.5."""
    if task.progress_percent is None:
        return None
    value = float(task.progress_percent)
    return int(value) if value.is_integer() else value


def apply_tasks(assignment: ProjectAssignment, rows: list[dict] | None) -> dict:
    """Make the tasks of `assignment` match `rows` (already validated). Returns what changed as {"task <id>": [before, after]},
    empty when nothing did. The caller holds the lock on the assignment and writes the history."""
    if rows is None:
        return {}
    held = {task.task_id: task for task in assignment.tasks.all()}
    incoming = {row['task_id']: row for row in rows}   # the same task twice in one list: the last one counts
    changes = {}
    for task_id, row in incoming.items():
        values = {field: row.get(field) for field in _FIELDS}
        values['task_description'] = values['task_description'] or ''   # may be sent as null
        task = held.get(task_id)
        before = _summary(task) if task and not task.is_removed else None
        if before is not None and all(getattr(task, field) == value for field, value in values.items()):
            continue
        is_text_changed = before is not None and task.task_description != values['task_description']
        task = task or ProjectTask(assignment=assignment, task_id=task_id)
        for field, value in values.items():
            setattr(task, field, value)
        task.is_removed = False
        task.save()
        changes[f'task {task_id}'] = [before, _summary(task) + (' · new description' if is_text_changed else '')]
    for task_id, task in held.items():
        if task_id not in incoming and not task.is_removed:
            task.is_removed = True
            task.save(update_fields=['is_removed', 'updated_at'])
            changes[f'task {task_id}'] = [_summary(task), None]
    return changes


def task_dict(task: ProjectTask) -> dict:
    return {
        'task_id':             task.task_id,
        'task_name':           task.task_name,
        'task_description':    task.task_description,
        'task_status':         task.task_status,
        'task_status_display': task.task_status_display,
        'progress_percent':    progress_number(task),
        'due_date':            task.due_date.isoformat() if task.due_date else None,
    }


def task_dicts(tasks: list[ProjectTask]) -> list[dict]:
    """The tasks of one assignment: open tasks first, the earliest due date on top."""
    ordered = sorted(tasks, key=lambda task: (task.task_status == TASK_COMPLETED, task.due_date or date.max, task.task_name))
    return [task_dict(task) for task in ordered]
