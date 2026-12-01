"""Payroll Entry (shadow bulk run): pre-run report, failure isolation, resume, lock, maker-checker, submit, cancel (fictional data)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.hrms.models import Holiday, REQ_PENDING, LeaveRequest
from apps.payroll.models import PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.models_payroll_entry import PayrollEntry, PayrollEntryEmployee
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_payroll_entry import (
    EntryError, SeparationOfDutiesError, claim_for_run, create_entry, entry_employees, process_entry,
)
from apps.payroll.services_payroll_entry_actions import cancel_entry, entry_summary, submit_entry
from apps.payroll.services_payroll_entry_report import validation_report

API = '/api/payroll/setup/entries'
START, END = date(2026, 4, 1), date(2026, 4, 30)


class EntryBase(TestCase):
    def setUp(self):
        cache.clear()
        settings, _ = PayrollSettings.objects.get_or_create()
        settings.payroll_based_on = 'leave'
        settings.save()
        Holiday.objects.all().delete()
        self.maker = make_user('pe-maker@test.com', role=make_role('pe_maker', permission_codenames=['payroll.view', 'payroll.edit']))
        self.checker = make_user('pe-checker@test.com', role=make_role('pe_checker', permission_codenames=['payroll.view', 'payroll.approve']))
        self.both = make_user('pe-both@test.com', role=make_role('pe_both', permission_codenames=['payroll.view', 'payroll.edit', 'payroll.approve']))
        self.approver_only = make_user('pe-appr@test.com', role=make_role('pe_appr', permission_codenames=['payroll.approve']))
        for code, formula in (('BASIC', 'base * 0.5'), ('HRA', 'BASIC * 0.4')):
            PayComponent.objects.create(code=code, name=code, category='earning', calculation_method='formula', formula=formula,
                                        depends_on_payment_days=code == 'BASIC', status='published')
        self.structure = PayStructure.objects.create(code='PE-STD', name='Std', status=PayStructure.STATUS_PUBLISHED)
        for order, code in enumerate(('BASIC', 'HRA')):
            PayStructureComponent.objects.create(structure=self.structure, component_code=code, order=order)
        self.people = [self.person(f'PE{n:03d}') for n in range(1, 6)]

    def person(self, code, with_assignment=True):
        employee = make_user(f'{code.lower()}@example.com', employee_id=code, full_name=f'Fictional {code}', date_of_joining=date(2025, 1, 1))
        if with_assignment:
            EmployeeCompensation.objects.create(employee=employee, pay_structure=self.structure, annual_ctc=Decimal('360000'),
                                                base=Decimal('30000'), effective_from=date(2026, 1, 1),
                                                status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now())
        return employee

    def run_entry(self, entry=None, user=None):
        entry = entry or create_entry(self.maker, START, END)
        claim_for_run(entry.pk, user or self.maker)
        process_entry(entry.pk)
        entry.refresh_from_db()
        return entry


class PreRunReportTests(EntryBase):
    def test_lists_codes_and_counts_only(self):
        no_assignment = self.person('PE900', with_assignment=False)
        LeaveRequest.objects.create(employee=self.people[0], leave_type='CL', start_date=date(2026, 4, 6), end_date=date(2026, 4, 6),
                                    total_days=Decimal('1'), status=REQ_PENDING)
        report = validation_report(entry_employees(START, END), START, END)
        self.assertEqual(report['no_assignment']['employee_codes'], [no_assignment.employee_id])
        self.assertEqual(report['pending_leave']['items'], [{'employee_code': 'PE001', 'count': 1}])
        self.assertTrue(report['no_assignment']['blocks_slip'])
        self.assertIsInstance(report['missing_payment_details']['count'], int)      # a number, never the details
        self.assertNotIn('account', str(report).lower())

    def test_unmarked_attendance_lists_code_and_day_count(self):
        with mock.patch('apps.payroll.services_payroll_entry_report.timezone.localdate', return_value=date(2026, 4, 10)):
            report = validation_report(entry_employees(START, END), START, END)
        item = next(row for row in report['unmarked_attendance']['items'] if row['employee_code'] == 'PE001')
        self.assertEqual(set(item), {'employee_code', 'days'})
        self.assertGreater(item['days'], 0)

    def test_joiner_in_the_period_is_listed(self):
        joiner = self.person('PE901')
        joiner.date_of_joining = date(2026, 4, 15)
        joiner.save(update_fields=['date_of_joining'])
        report = validation_report(entry_employees(START, END), START, END)
        self.assertIn('PE901', report['joiners']['employee_codes'])


class RunTests(EntryBase):
    def test_all_slips_created_and_counts_match(self):
        entry = self.run_entry()
        self.assertEqual((entry.status, entry.created_count, entry.failed_count, entry.processed_count),
                         (PayrollEntry.STATUS_SLIPS_CREATED, 5, 0, 5))
        self.assertEqual(SalarySlip.objects.filter(entry_rows__entry=entry).count(), 5)
        self.assertTrue(all(slip.is_shadow for slip in SalarySlip.objects.all()))

    def test_one_failure_does_not_stop_the_others_and_shows_code_and_reason_only(self):
        broken = self.person('PE902', with_assignment=False)
        entry = self.run_entry()
        self.assertEqual((entry.created_count, entry.failed_count), (5, 1))
        row = entry.employees.get(employee=broken)
        self.assertEqual(row.status, PayrollEntryEmployee.STATUS_FAILED)
        self.assertTrue(row.error.startswith('PE902'))
        self.assertIsNone(re.search(r'\d+\.\d{2}', row.error))                # no amounts in an error

    def test_unexpected_error_for_one_employee_is_contained(self):
        from apps.payroll import services_payroll_entry as module
        real = module.create_slip

        def flaky(employee, *args, **kwargs):
            if employee.employee_id == 'PE003':
                raise RuntimeError('boom 12345')
            return real(employee, *args, **kwargs)

        with mock.patch.object(module, 'create_slip', side_effect=flaky):
            entry = self.run_entry()
        row = entry.employees.get(employee__employee_id='PE003')
        self.assertEqual((entry.created_count, entry.failed_count), (4, 1))
        self.assertNotIn('12345', row.error)                  # the raw exception text never reaches the screen

    def test_resume_after_a_crash_creates_no_duplicates(self):
        from apps.payroll import services_payroll_entry as module
        real = module.create_slip
        calls = {'n': 0}

        def crash_on_third(employee, *args, **kwargs):
            calls['n'] += 1
            if calls['n'] == 3:
                raise KeyboardInterrupt()                      # not an Exception: simulates the worker dying mid-run
            return real(employee, *args, **kwargs)

        entry = create_entry(self.maker, START, END)
        claim_for_run(entry.pk, self.maker)
        with mock.patch.object(module, 'create_slip', side_effect=crash_on_third), self.assertRaises(KeyboardInterrupt):
            process_entry(entry.pk, chunk_size=2)
        entry.refresh_from_db()
        self.assertEqual(entry.status, PayrollEntry.STATUS_CREATING)
        done_before = entry.employees.exclude(status=PayrollEntryEmployee.STATUS_PENDING).count()
        self.assertEqual(done_before, 2)
        with self.assertRaises(EntryError):                    # a live run cannot be claimed twice
            claim_for_run(entry.pk, self.maker)
        PayrollEntry.objects.filter(pk=entry.pk).update(heartbeat_at=timezone.now() - timezone.timedelta(minutes=10))
        claim_for_run(entry.pk, self.maker)                    # stalled: taken over
        process_entry(entry.pk)
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.created_count), (PayrollEntry.STATUS_SLIPS_CREATED, 5))
        self.assertEqual(SalarySlip.objects.count(), 5)        # one slip each, no duplicates

    def test_retry_failed_picks_up_only_the_failed(self):
        late = self.person('PE903', with_assignment=False)
        entry = self.run_entry()
        EmployeeCompensation.objects.create(employee=late, pay_structure=self.structure, annual_ctc=Decimal('360000'), base=Decimal('30000'),
                                            effective_from=date(2026, 1, 1), status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now())
        claim_for_run(entry.pk, self.maker, retry_failed=True)
        process_entry(entry.pk)
        entry.refresh_from_db()
        self.assertEqual((entry.created_count, entry.failed_count), (6, 0))
        self.assertEqual(SalarySlip.objects.count(), 6)

    def test_cancel_while_running_stops_quietly(self):
        entry = create_entry(self.maker, START, END)
        claim_for_run(entry.pk, self.maker)
        PayrollEntry.objects.filter(pk=entry.pk).update(status=PayrollEntry.STATUS_CANCELLED)
        process_entry(entry.pk)
        self.assertEqual(SalarySlip.objects.count(), 0)


class LockTests(EntryBase):
    def test_second_active_entry_for_same_or_overlapping_period_is_refused(self):
        create_entry(self.maker, START, END)
        with self.assertRaises(EntryError):
            create_entry(self.maker, START, END)
        with self.assertRaises(EntryError):
            create_entry(self.maker, date(2026, 4, 15), date(2026, 5, 15))

    def test_a_cancelled_entry_frees_the_period(self):
        entry = create_entry(self.maker, START, END)
        cancel_entry(entry.pk, self.maker, 'wrong filters')
        self.assertEqual(create_entry(self.maker, START, END).status, PayrollEntry.STATUS_DRAFT)

    def test_database_refuses_a_duplicate_even_if_the_service_check_is_skipped(self):
        from django.db import IntegrityError, transaction
        create_entry(self.maker, START, END)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PayrollEntry.objects.create(period_start=START, period_end=END, posting_date=END)


class MakerCheckerTests(EntryBase):
    def test_preparer_cannot_submit_even_with_the_permission(self):
        entry = create_entry(self.both, START, END)
        self.run_entry(entry, user=self.both)
        with self.assertRaises(SeparationOfDutiesError):
            submit_entry(entry.pk, self.both)

    def test_whoever_ran_the_slips_cannot_submit(self):
        entry = create_entry(self.maker, START, END)
        self.run_entry(entry, user=self.checker)
        with self.assertRaises(SeparationOfDutiesError):
            submit_entry(entry.pk, self.checker)

    def test_superuser_who_prepared_cannot_submit(self):
        boss = make_user('pe-boss@test.com', is_superuser=True)
        entry = create_entry(boss, START, END)
        self.run_entry(entry, user=boss)
        with self.assertRaises(SeparationOfDutiesError):
            submit_entry(entry.pk, boss)

    def test_api_refuses_the_preparer_and_a_user_without_payroll_approve(self):
        entry = self.run_entry()
        client = APIClient()
        client.force_authenticate(self.maker)
        self.assertEqual(client.post(f'{API}/{entry.pk}/submit/', {}, format='json').status_code, 403)        # lacks payroll.approve
        own = create_entry(self.both, date(2026, 5, 1), date(2026, 5, 31))
        self.run_entry(own, user=self.both)
        client.force_authenticate(self.both)
        response = client.post(f'{API}/{own.pk}/submit/', {}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('someone else', response.json()['message'])
        own.refresh_from_db()
        self.assertEqual(own.status, PayrollEntry.STATUS_SLIPS_CREATED)

    def test_a_different_approver_can_submit_and_every_slip_is_submitted(self):
        entry = self.run_entry()
        client = APIClient()
        client.force_authenticate(self.checker)
        self.assertEqual(client.post(f'{API}/{entry.pk}/submit/', {}, format='json').status_code, 200)
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.submitted_by_id), (PayrollEntry.STATUS_SUBMITTED, self.checker.pk))
        self.assertFalse(SalarySlip.objects.exclude(status=SalarySlip.STATUS_SUBMITTED).exists())
        self.assertTrue(AuditLog.objects.filter(action='payroll_entry_submitted').exists())

    def test_failed_employees_must_be_acknowledged_before_submit(self):
        self.person('PE904', with_assignment=False)
        entry = self.run_entry()
        with self.assertRaises(EntryError):
            submit_entry(entry.pk, self.checker)
        self.assertEqual(submit_entry(entry.pk, self.checker, acknowledge_failed=True).status, PayrollEntry.STATUS_SUBMITTED)

    def test_slip_endpoint_cannot_bypass_the_entry_submit(self):
        entry = self.run_entry()
        slip = entry.employees.first().slip
        client = APIClient()
        client.force_authenticate(self.maker)
        self.assertEqual(client.post(f'/api/payroll/setup/slips/{slip.pk}/submit/').status_code, 400)


class CancelAndSummaryTests(EntryBase):
    def test_cancel_keeps_everything_and_records_who_and_why(self):
        entry = self.run_entry()
        submit_entry(entry.pk, self.checker)
        cancel_entry(entry.pk, self.checker, 'posted in error')
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.cancelled_by_id, entry.cancel_reason), (PayrollEntry.STATUS_CANCELLED, self.checker.pk, 'posted in error'))
        self.assertEqual(SalarySlip.objects.count(), 5)                                  # nothing hard-deleted
        self.assertFalse(SalarySlip.objects.exclude(status=SalarySlip.STATUS_CANCELLED).exists())
        self.assertEqual(entry.employees.count(), 5)
        self.assertTrue(AuditLog.objects.filter(action='payroll_entry_cancelled').exists())

    def test_cancel_needs_a_reason(self):
        entry = self.run_entry()
        with self.assertRaises(EntryError):
            cancel_entry(entry.pk, self.maker, '  ')

    def test_summary_totals(self):
        entry = self.run_entry()
        summary = entry_summary(entry)
        self.assertEqual((summary['headcount'], summary['total_gross'], summary['total_net']), (5, Decimal('105000.00'), Decimal('105000.00')))

    def test_money_only_for_payroll_view(self):
        entry = self.run_entry()
        viewer = APIClient()
        viewer.force_authenticate(self.checker)
        self.assertIn('summary', viewer.get(f'{API}/{entry.pk}/').json()['data'])
        approver = APIClient()
        approver.force_authenticate(self.approver_only)
        body = approver.get(f'{API}/{entry.pk}/').json()['data']
        self.assertNotIn('summary', body)
        self.assertEqual(body['created_count'], 5)
        nobody = APIClient()
        nobody.force_authenticate(make_user('pe-none@test.com', role=make_role('pe_none', permission_codenames=['attendance.view'])))
        self.assertEqual(nobody.get(f'{API}/{entry.pk}/').status_code, 403)


class ApiFlowTests(EntryBase):
    def test_create_validate_run_errors_list(self):
        self.person('PE905', with_assignment=False)
        client = APIClient()
        client.force_authenticate(self.maker)
        body = {'period_start': '2026-04-01', 'period_end': '2026-04-30'}
        report = client.post(f'{API}/validate/', body, format='json').json()['data']
        self.assertEqual(report['no_assignment']['employee_codes'], ['PE905'])
        created = client.post(f'{API}/', body, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        entry_id = created.json()['data']['id']
        self.assertEqual(client.post(f'{API}/', body, format='json').status_code, 400)       # one active run per period
        queued = mock.patch('apps.payroll.views.setup.entries.run_payroll_entry.delay', side_effect=process_entry)   # run the job inline, whatever the broker
        with queued, self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(client.post(f'{API}/{entry_id}/run/', {}, format='json').status_code, 202)
        errors = client.get(f'{API}/{entry_id}/errors/').json()['data']
        self.assertEqual([row['employee_code'] for row in errors['results']], ['PE905'])
        self.assertEqual(client.get(f'{API}/').json()['data']['count'], 1)
