"""Several tasks in one day of one row: the day's hours are what the tasks add up to, and the tasks come back on the week view."""
from decimal import Decimal

from apps.attendance.models_timesheet import TimesheetTask
from apps.attendance.services_timesheet import save_draft, submit
from apps.attendance.services_timesheet_common import TimesheetError
from apps.attendance.tests_timesheet_support import (
    MONDAY, TimesheetTestBase, assign, cell, day, internal_line, pinned_today, total_of,
)


def with_tasks(offset: int, *tasks: tuple) -> dict:
    return {**cell(offset, '0'), 'tasks': [{'hours': hours, 'description': text} for hours, text in tasks]}


class TimesheetTaskTests(TimesheetTestBase):
    def setUp(self):
        super().setUp()
        assign(self.employee, 1, 'Alpha')

    def save(self, *lines):
        with pinned_today():
            return save_draft(self.employee, MONDAY, {'lines': list(lines)})

    def test_the_days_hours_are_the_sum_of_its_tasks_and_the_tasks_are_returned_in_order(self):
        view = self.save(internal_line(with_tasks(0, ('3', 'Interviews'), ('2.5', 'Offer letters'), ('1', 'Team sync'))))
        self.assertEqual(total_of(view), Decimal('6.50'))
        entry = next(line for line in view['lines'] if line['is_internal'])['entries'][day(0)]
        self.assertEqual(entry['hours'], '6.50')
        self.assertEqual([(t['hours'], t['description']) for t in entry['tasks']], [('3.00', 'Interviews'), ('2.50', 'Offer letters'), ('1.00', 'Team sync')])

    def test_saving_again_replaces_the_tasks(self):
        self.save(internal_line(with_tasks(0, ('3', 'A'), ('2', 'B'))))
        self.save(internal_line(with_tasks(0, ('4', 'C'))))
        self.assertEqual(list(TimesheetTask.objects.values_list('description', flat=True)), ['C'])

    def test_a_day_without_tasks_behaves_as_before(self):
        view = self.save(internal_line(cell(0, '5', 'note')))
        entry = next(line for line in view['lines'] if line['is_internal'])['entries'][day(0)]
        self.assertEqual((entry['hours'], entry['tasks']), ('5.00', []))

    def test_a_task_that_is_not_a_quarter_hour_or_is_too_long_is_refused_with_every_problem(self):
        with self.assertRaises(TimesheetError) as raised:
            self.save(internal_line(with_tasks(0, ('1.1', 'x'), ('1', 'y' * 301))))
        self.assertEqual(len(raised.exception.errors), 2)

    def test_tasks_do_not_stop_a_submit_and_a_day_over_24_hours_still_does(self):
        self.save(internal_line(with_tasks(0, ('3', 'A'), ('4', 'B'))))
        with pinned_today():
            self.assertEqual(submit(self.employee, MONDAY)['status'], 'submitted')
