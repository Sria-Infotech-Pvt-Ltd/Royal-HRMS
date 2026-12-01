"""
Performance check for the Payroll Entry bulk run on FICTIONAL employees. Everything it creates is rolled back at the end.

    python manage.py payroll_entry_perf                 # 5,000 employees
    python manage.py payroll_entry_perf --employees 500

Prints the run time and the number of database queries for creating the entry, the pre-run report and the slip run, and the
average per employee. Refuses to run unless DEBUG is on (it is a development tool).
"""
import time
from collections import deque
from datetime import date
from decimal import Decimal

from django.conf import settings as django_settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.payroll.models import PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.services_payroll_entry import claim_for_run, create_entry, entry_employees, process_entry
from apps.payroll.services_payroll_entry_report import validation_report
from apps.payroll.models_payroll_entry import PayrollEntry

START, END = date(2099, 4, 1), date(2099, 4, 30)


class Command(BaseCommand):
    help = 'Time a Payroll Entry run on fictional employees (nothing is kept).'

    def add_arguments(self, parser):
        parser.add_argument('--employees', type=int, default=5000)
        parser.add_argument('--show-queries', action='store_true', help='List the most repeated queries of each step.')

    def handle(self, *args, **options):
        if not django_settings.DEBUG:
            raise CommandError('This is a development tool: run it with DEBUG on, never on a live server.')
        count = options['employees']
        self.show_queries = options['show_queries']
        with transaction.atomic():
            admin = self._seed(count)
            self._measure(admin, count)
            transaction.set_rollback(True)
        self.stdout.write('Everything above was rolled back.')

    def _seed(self, count):
        settings, _ = PayrollSettings.objects.get_or_create()
        settings.payroll_based_on, settings.payment_days_divisor = 'leave', PayrollSettings.DIVISOR_FIXED_26
        settings.save()
        for code, category, formula, prorated in (('PERF_BASIC', 'earning', 'base * 0.5', True), ('PERF_HRA', 'earning', 'PERF_BASIC * 0.4', False),
                                                  ('PERF_SPECIAL', 'earning', 'base * 0.1', True), ('PERF_PF', 'deduction', 'round(min(PERF_BASIC, 15000) * 0.12)', False)):
            PayComponent.objects.create(code=code, name=code, category=category, calculation_method='formula', formula=formula,
                                        depends_on_payment_days=prorated, status='published')
        structure = PayStructure.objects.create(code='PERF-STD', name='Perf', status=PayStructure.STATUS_PUBLISHED)
        for order, code in enumerate(('PERF_BASIC', 'PERF_HRA', 'PERF_SPECIAL', 'PERF_PF')):
            PayStructureComponent.objects.create(structure=structure, component_code=code, order=order)
        admin = User.objects.create(email='perf-admin@example.com', full_name='Perf Admin', employee_id='PERFADM', date_of_joining=date(2020, 1, 1))
        users = User.objects.bulk_create([
            User(email=f'perf{n:05d}@example.com', full_name=f'Fictional {n}', employee_id=f'PF{n:05d}', date_of_joining=date(2020, 1, 1))
            for n in range(count)
        ], batch_size=1000)
        EmployeeCompensation.objects.bulk_create([
            EmployeeCompensation(employee=user, pay_structure=structure, annual_ctc=Decimal('360000'), base=Decimal('30000'),
                                 effective_from=date(2020, 1, 1), status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now())
            for user in users
        ], batch_size=1000)
        return admin

    def _timed(self, label, function):
        connection.queries_log = deque(maxlen=10_000_000)          # Django keeps only the last 9,000 queries by default
        with CaptureQueriesContext(connection) as queries:
            started = time.perf_counter()
            result = function()
            seconds = time.perf_counter() - started
        self.stdout.write(f'{label:<28} {seconds:8.1f} s   {len(queries):>8} queries')
        if self.show_queries:
            from collections import Counter
            for text, times in Counter(q['sql'][:110] for q in queries.captured_queries).most_common(12):
                self.stdout.write(f'    {times:>6} x {text}')
        return result, seconds, len(queries)

    def _measure(self, admin, count):
        self.stdout.write(f'Fictional employees: {count}')
        entry, *_ = self._timed('create entry', lambda: create_entry(admin, START, END))
        self._timed('pre-run report', lambda: validation_report(entry_employees(START, END), START, END))
        claim_for_run(entry.pk, admin)
        _, seconds, queries = self._timed('slip run (all employees)', lambda: process_entry(entry.pk))
        entry = PayrollEntry.objects.get(pk=entry.pk)
        self.stdout.write(f'Result: {entry.get_status_display()}, {entry.created_count} created, {entry.failed_count} failed')
        self.stdout.write(f'Slip run per employee: {seconds / count * 1000:.1f} ms, {queries / count:.1f} queries')
