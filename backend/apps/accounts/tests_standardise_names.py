from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.factories import make_user
from apps.accounts.models import AuditLog, User


def _run(*args) -> str:
    out = StringIO()
    call_command('standardise_names', *args, stdout=out)
    return out.getvalue()


class StandardiseNamesTests(TestCase):
    def setUp(self):
        self.messy = make_user('messy.names@real.test', full_name='dURGA   pRASAD')
        self.fixture = make_user('qa.lead@example.com', full_name='QA Lead')

    def test_report_only_changes_nothing_and_hides_names(self):
        text = _run()
        self.assertIn('would change', text)
        self.assertNotIn('dURGA', text)
        self.messy.refresh_from_db()
        self.assertEqual(self.messy.full_name, 'dURGA   pRASAD')

    def test_apply_cleans_names_logs_it_and_skips_test_domain(self):
        _run('--apply')
        self.assertEqual(User.objects.get(pk=self.messy.pk).full_name, 'Durga Prasad')
        self.assertEqual(User.objects.get(pk=self.fixture.pk).full_name, 'QA Lead')
        self.assertTrue(AuditLog.objects.filter(action='name_standardised', object_id=str(self.messy.pk)).exists())
