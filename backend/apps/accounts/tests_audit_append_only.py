"""The audit table is append-only in the database: no edit, no delete, except the user link going blank when a user is deleted."""
from django.db import IntegrityError, InternalError, ProgrammingError, transaction
from django.test import TestCase

from apps.accounts.audit_immutability import allow_purge_in_this_transaction
from apps.accounts.factories import make_user
from apps.accounts.models import AuditLog


class AuditLogAppendOnlyTests(TestCase):
    def setUp(self):
        self.user = make_user('audit-trigger@test.com')
        self.entry = AuditLog.objects.create(user=self.user, action='test_action', module='accounts', changes={'a': 1})

    def test_a_row_cannot_be_edited(self):
        with self.assertRaises((InternalError, ProgrammingError, IntegrityError)), transaction.atomic():
            AuditLog.objects.filter(pk=self.entry.pk).update(action='tampered')
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.action, 'test_action')

    def test_a_row_cannot_be_deleted(self):
        with self.assertRaises((InternalError, ProgrammingError, IntegrityError)), transaction.atomic():
            AuditLog.objects.filter(pk=self.entry.pk).delete()
        self.assertTrue(AuditLog.objects.filter(pk=self.entry.pk).exists())

    def test_deleting_a_user_keeps_their_rows_and_only_blanks_the_link(self):
        self.user.delete()
        self.entry.refresh_from_db()
        self.assertIsNone(self.entry.user_id)
        self.assertEqual(self.entry.action, 'test_action')

    def test_maintenance_that_must_purge_can_say_so_for_its_own_transaction(self):
        allow_purge_in_this_transaction()
        AuditLog.objects.filter(pk=self.entry.pk).delete()
        self.assertFalse(AuditLog.objects.filter(pk=self.entry.pk).exists())
