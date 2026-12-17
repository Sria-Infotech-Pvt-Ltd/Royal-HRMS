"""The one-off repair command that confirms employees a bulk import wrongly left on probation."""
from __future__ import annotations

import datetime
import uuid
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.accounts.factories import make_user
from apps.accounts.models import AuditLog, User
from apps.accounts.models_import_invite import EmployeeImportInvite


def _run(*args) -> str:
    out = StringIO()
    call_command('confirm_imported_employees', *args, stdout=out)
    return out.getvalue()


class ConfirmImportedEmployeesTests(TestCase):
    def setUp(self):
        self.batch = uuid.uuid4()
        self.old = self._person('cie_old@test.com', 'CI001', datetime.date(2024, 1, 10), imported=True)
        self.recent = self._person('cie_recent@test.com', 'CI002', datetime.date(2026, 12, 1), imported=True)
        self.typed = self._person('cie_typed@test.com', 'CI003', datetime.date(2024, 1, 10), imported=False)   # hired one by one: never touched
        self.done = self._person('cie_done@test.com', 'CI004', datetime.date(2024, 1, 10), imported=True, status=User.EMPLOYMENT_STATUS_CONFIRMED)

    def _person(self, email, code, joined, imported, status=User.EMPLOYMENT_STATUS_PROBATION):
        user = make_user(email, employee_id=code)
        User.objects.filter(pk=user.pk).update(employment_status=status, date_of_joining=joined)
        if imported:
            EmployeeImportInvite.objects.create(batch_id=self.batch, user=user, status='sent')
        return user

    def status_of(self, user):
        return User.objects.get(pk=user.pk).employment_status

    def test_dry_run_lists_people_and_changes_nothing(self):
        text = _run()
        self.assertIn('2 employee(s)', text)
        self.assertIn('CI001', text)
        self.assertNotIn('cie_old@test.com', text)                      # IDs only, never emails or names
        self.assertEqual(self.status_of(self.old), User.EMPLOYMENT_STATUS_PROBATION)
        self.assertEqual(AuditLog.objects.filter(action='employee_confirmed').count(), 0)

    def test_apply_confirms_only_imported_people_still_on_probation(self):
        _run('--apply', '--effective-date', '17-12-2026')
        self.assertEqual(self.status_of(self.old), User.EMPLOYMENT_STATUS_CONFIRMED)
        self.assertEqual(self.status_of(self.recent), User.EMPLOYMENT_STATUS_CONFIRMED)
        self.assertEqual(self.status_of(self.typed), User.EMPLOYMENT_STATUS_PROBATION)
        self.assertEqual(str(User.objects.get(pk=self.old.pk).confirmation_date), '2026-12-17')
        entries = AuditLog.objects.filter(action='employee_confirmed')
        self.assertEqual(sorted(e.changes['employee_id'] for e in entries), ['CI001', 'CI002'])
        self.assertNotIn('full_name', entries[0].changes)

    def test_joined_before_leaves_recent_joiners_on_probation(self):
        _run('--apply', '--joined-before', '01-10-2026')
        self.assertEqual(self.status_of(self.old), User.EMPLOYMENT_STATUS_CONFIRMED)
        self.assertEqual(self.status_of(self.recent), User.EMPLOYMENT_STATUS_PROBATION)

    def test_employee_ids_and_batch_filters(self):
        _run('--apply', '--employee-ids', 'CI002')
        self.assertEqual(self.status_of(self.old), User.EMPLOYMENT_STATUS_PROBATION)
        self.assertEqual(self.status_of(self.recent), User.EMPLOYMENT_STATUS_CONFIRMED)
        _run('--apply', '--batch', str(uuid.uuid4()))                  # a batch that created nobody changes nobody
        self.assertEqual(self.status_of(self.old), User.EMPLOYMENT_STATUS_PROBATION)

    def test_bad_date_is_refused_and_a_second_run_finds_nobody(self):
        with self.assertRaises(CommandError):
            _run('--joined-before', 'not-a-date')
        _run('--apply')
        self.assertIn('0 employee(s)', _run('--apply'))
