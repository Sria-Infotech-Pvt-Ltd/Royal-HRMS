"""Payroll entry rules added after Phase 3: who may cancel, the failed-employee confirmation, and the branch / department /
designation filters (fictional data)."""
from __future__ import annotations

from datetime import date

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll.models_payroll_entry import PayrollEntry
from apps.payroll.services_payroll_entry import (
    EntryError, EntryPermissionError, SeparationOfDutiesError, create_entry, entry_employees,
)
from apps.payroll.services_payroll_entry_actions import cancel_entry, submit_entry
from apps.payroll.tests_payroll_entry import API, END, START, EntryBase


class CancelPermissionTests(EntryBase):
    def test_a_draft_entry_needs_payroll_edit_to_cancel(self):
        entry = create_entry(self.maker, START, END)
        with self.assertRaises(EntryPermissionError):
            cancel_entry(entry.pk, self.approver_only, 'not mine')
        self.assertEqual(cancel_entry(entry.pk, self.maker, 'wrong dates').status, PayrollEntry.STATUS_CANCELLED)

    def test_a_submitted_entry_needs_payroll_approve_not_just_edit(self):
        entry = self.run_entry()
        submit_entry(entry.pk, self.checker)
        editor = make_user('pe-editor2@test.com', role=make_role('pe_editor2', permission_codenames=['payroll.view', 'payroll.edit']))
        with self.assertRaises(EntryPermissionError):
            cancel_entry(entry.pk, editor, 'trying')
        client = APIClient()
        client.force_authenticate(editor)
        self.assertEqual(client.post(f'{API}/{entry.pk}/cancel/', {'reason': 'x'}, format='json').status_code, 403)

    def test_the_preparer_cannot_cancel_a_submitted_entry(self):
        entry = create_entry(self.both, START, END)
        self.run_entry(entry, user=self.both)
        submit_entry(entry.pk, self.checker)
        with self.assertRaises(SeparationOfDutiesError):
            cancel_entry(entry.pk, self.both, 'undo my own work')
        client = APIClient()
        client.force_authenticate(self.both)
        self.assertEqual(client.post(f'{API}/{entry.pk}/cancel/', {'reason': 'x'}, format='json').status_code, 400)

    def test_whoever_only_started_the_slip_run_cannot_cancel_a_submitted_entry(self):
        entry = create_entry(self.maker, date(2026, 6, 1), date(2026, 6, 30))
        self.run_entry(entry, user=self.both)
        submit_entry(entry.pk, self.checker)
        with self.assertRaises(SeparationOfDutiesError):
            cancel_entry(entry.pk, self.both, 'undo')

    def test_a_different_approver_can_cancel_a_submitted_entry(self):
        entry = self.run_entry()
        submit_entry(entry.pk, self.checker)
        self.assertEqual(cancel_entry(entry.pk, self.both, 'posted in error').status, PayrollEntry.STATUS_CANCELLED)


class FailedConfirmationTests(EntryBase):
    def test_confirmation_is_recorded_with_user_and_failed_count(self):
        self.person('PE910', with_assignment=False)
        self.person('PE911', with_assignment=False)
        entry = self.run_entry()
        with self.assertRaises(EntryError) as raised:
            submit_entry(entry.pk, self.checker)
        self.assertIn('2 employees failed and will not be paid in this run', raised.exception.problems[0])
        submit_entry(entry.pk, self.checker, acknowledge_failed=True)
        log = AuditLog.objects.get(action='payroll_entry_failed_acknowledged')
        self.assertEqual((log.user_id, log.changes['failed_count']), (self.checker.pk, 2))
        self.assertIn('confirmed_at', log.changes)

    def test_no_confirmation_row_when_nobody_failed(self):
        entry = self.run_entry()
        submit_entry(entry.pk, self.checker)
        self.assertFalse(AuditLog.objects.filter(action='payroll_entry_failed_acknowledged').exists())


class FilterTests(EntryBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        for code, branch, department, designation in (('FL1', 'Hyderabad', 'Finance', 'Analyst'), ('FL2', 'Pune', 'Finance', 'Manager'),
                                                      ('FL3', 'Pune', 'Sales', 'Analyst')):
            employee = self.person(code)
            employee.branch, employee.department, employee.designation = branch, department, designation
            employee.save(update_fields=['branch', 'department', 'designation'])

    def codes(self, **filters):
        return sorted(e.employee_id for e in entry_employees(START, END, filters) if e.employee_id.startswith('FL'))

    def test_each_filter_narrows_the_employees(self):
        self.assertEqual(self.codes(branch='pune'), ['FL2', 'FL3'])                       # not case sensitive
        self.assertEqual(self.codes(department='Finance'), ['FL1', 'FL2'])
        self.assertEqual(self.codes(designation='Analyst'), ['FL1', 'FL3'])
        self.assertEqual(self.codes(branch='Pune', department='Finance', designation='Manager'), ['FL2'])
        self.assertEqual(self.codes(), ['FL1', 'FL2', 'FL3'])

    def test_an_entry_keeps_its_filters_and_only_those_employees(self):
        entry = create_entry(self.maker, START, END, {'branch': 'Pune', 'department': 'Finance', 'junk': 'ignored'})
        self.assertEqual(entry.filters, {'branch': 'Pune', 'department': 'Finance'})
        self.assertEqual(list(entry.employees.values_list('employee__employee_id', flat=True)), ['FL2'])

    def test_filters_that_match_nobody_are_refused(self):
        with self.assertRaises(EntryError):
            create_entry(self.maker, START, END, {'branch': 'Nowhere'})

    def test_the_api_applies_the_filters(self):
        client = APIClient()
        client.force_authenticate(self.maker)
        body = {'period_start': '2026-04-01', 'period_end': '2026-04-30', 'designation': 'Manager'}
        self.assertEqual(client.post(f'{API}/validate/', body, format='json').json()['data']['employees'], 1)
        self.assertEqual(client.post(f'{API}/', body, format='json').json()['data']['total_employees'], 1)
