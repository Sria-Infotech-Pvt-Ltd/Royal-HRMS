"""Shared set-up for the confirmation tests: made-up people, payroll's own fixture, and a mailbox in memory (no mail ever leaves)."""
from __future__ import annotations

import datetime
import re
import uuid
from decimal import Decimal
from unittest import mock

import pypdfium2 as pdfium
from django.core import mail
from django.core.cache import cache
from django.core.mail import get_connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmployeeCodeSeries, User
from apps.payroll.testing_ctc_fixtures import CtcFixture

SMTP = 'apps.accounts.utils._get_smtp_connection'
CTC = Decimal('720000')
ALL_RIGHTS = ['employees.view', 'employees.edit', 'employees.confirm', 'payroll.view', 'payroll.edit']


def test_mailbox():
    return get_connection('django.core.mail.backends.locmem.EmailBackend'), 'hr@test.invalid', None


def broken_mailbox():
    raise ConnectionError('mail server for staff@example.com refused the connection')


def text_of(pdf: bytes) -> str:
    document = pdfium.PdfDocument(pdf)
    try:
        return re.sub(r'\s+', ' ', ' '.join(page.get_textpage().get_text_range() for page in document))
    finally:
        document.close()


def api(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class ConfirmationCase(CtcFixture):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.today = timezone.localdate()
        EmployeeCodeSeries.objects.update_or_create(employment_type='Permanent', defaults={
            'range_start': 7700000, 'range_end': 7709999, 'next_sequence': 7700001})
        self.hr = self.person('hr', ALL_RIGHTS, full_name='Hr Person')
        User.objects.filter(pk=self.employee.pk).update(
            employment_status='probation', employee_type='Contract', designation='Developer', full_name='Asha Verma')
        self.employee.refresh_from_db()
        mailbox = mock.patch(SMTP, test_mailbox)
        mailbox.start()
        self.addCleanup(mailbox.stop)
        # The letters normally go out on a thread of their own; a test sees only its own database transaction, so they are sent in place.
        in_place = mock.patch('apps.accounts.services_confirmation._in_background', lambda work: work())
        in_place.start()
        self.addCleanup(in_place.stop)

    def person(self, name: str, rights: list[str], branch: str | None = None, **extra) -> User:
        return make_user(f'{name}.confirm@example.com', role=make_role(f'confirm_{name}', permission_codenames=rights),
                         employee_id=f'CF{name[:6].upper()}', branch=branch or self.branch_a.branch_name, **extra)

    def intern(self, months_ago: int = 7, period: int = 6) -> User:
        joined = self.today - datetime.timedelta(days=31 * months_ago)
        return make_user('intern.confirm@example.com', employee_id='INT0001', full_name='Ravi Kumar', branch=self.branch_a.branch_name,
                         designation='Design Intern', employee_type='Intern', date_of_joining=joined, internship_period_months=period)

    def body(self, **changes) -> dict:
        return {'reason': 'probation_completed', 'effective_date': self.today.isoformat(), 'annual_ctc': str(CTC),
                'request_key': str(uuid.uuid4()), **changes}

    def mailed(self) -> list[tuple[str, int]]:
        """Every e-mail so far: which letter its subject names, and how many files it carries."""
        return [(message.subject.split(' from ')[0], len(message.attachments)) for message in mail.outbox]

    def url(self, tail: str, employee: User | None = None) -> str:
        return f'/api/employees/{(employee or self.employee).employee_id}/{tail}'

    def apply(self, employee: User | None = None, user: User | None = None, **changes):
        """The final Apply, with what runs after the commit (letters and e-mail)."""
        with self.captureOnCommitCallbacks(execute=True):
            return api(user or self.hr).post(self.url('confirm/', employee), self.body(**changes), format='json')
