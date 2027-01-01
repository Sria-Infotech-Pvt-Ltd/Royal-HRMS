"""
Payroll Entry: pick the employees, check, create the slips in the background, and keep it safe to repeat.

  create_entry      picks the employees (filters), refuses a second active entry for the same or an overlapping period (a lock
                    plus a database rule), and stores one row per employee.
  claim_for_run     the ONLY way a run starts: atomically moves draft / slips_created / a stalled run to "creating". A second
                    claim while a run is alive is refused, so two workers never process one entry.
  process_entry     makes a slip for every pending row, a chunk at a time. One employee failing records code + reason on their
                    row and never stops the others. Rows already done are skipped, and create_slip recalculates (never
                    duplicates) a draft that exists, so re-running after a crash continues where it stopped.
Submitting and cancelling are in services_payroll_entry_actions. Everything is shadow: nothing reaches live payroll.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Exists, Prefetch, Q
from django.utils import timezone

from core.employee_order import employee_id_order
from apps.accounts.models import User
from apps.accounts.services_lifecycle_status import _applicable_separations, ended_separation_q, joined_q
from apps.hrms.models import SEP_APPROVED, SeparationRequest
from apps.payroll.models import PayrollSettings
from apps.payroll.models_payroll_entry import PayrollEntry, PayrollEntryEmployee
from apps.payroll.services_salary_masters import MastersError, audit
from apps.payroll.services_salary_slip import RunCache, create_slip

logger = logging.getLogger(__name__)

CHUNK_SIZE = 100
STALE_AFTER = timedelta(minutes=5)         # a run with no sign of life for this long has stopped and may be resumed
FILTER_KEYS = ('branch', 'department', 'designation')
RUNNABLE = (PayrollEntry.STATUS_DRAFT, PayrollEntry.STATUS_SLIPS_CREATED)


class EntryError(MastersError):
    """The entry cannot do that (wrong state, duplicate period, nobody picked ...). `problems` lists the reasons."""


class EntryPermissionError(EntryError):
    """The person lacks the permission this step needs (the view turns it into a 403)."""


class SeparationOfDutiesError(EntryError):
    """The person who prepared an entry tried to submit it."""


def _clean_filters(filters: dict | None) -> dict:
    return {key: str(value).strip() for key, value in (filters or {}).items() if key in FILTER_KEYS and str(value or '').strip()}


def entry_employees(start: date, end: date, filters: dict | None = None) -> list:
    """The people a run for [start, end] covers: joined by the period's end, not left before it began, with an employee id. Active
    accounts that are not disabled, plus anyone whose last working day falls inside the period (their account may already be switched off)."""
    leaving_in_period = Exists(_applicable_separations().filter(proposed_last_working_day__range=(start, end)))
    employees = User.objects.filter(joined_q(end)).filter(~ended_separation_q(start)).filter(Q(is_active=True, login_disabled=False) | Q(leaving_in_period))
    employees = employees.exclude(employee_id='')
    chosen = _clean_filters(filters)
    if chosen.get('branch'):
        employees = employees.filter(branch__iexact=chosen['branch'])
    if chosen.get('designation'):
        employees = employees.filter(designation__iexact=chosen['designation'])
    if chosen.get('department'):
        from apps.accounts.services_approval import filter_queryset_by_department_name
        employees = filter_queryset_by_department_name(employees, chosen['department'])
    approved = Prefetch('separation_requests', queryset=SeparationRequest.objects.filter(status=SEP_APPROVED), to_attr='directory_approved_separations')
    return list(employees.prefetch_related(approved).order_by(*employee_id_order()))


def _company_lock() -> None:
    """One mutex for everything that starts or changes the company's payroll entries (a single company per installation)."""
    settings = PayrollSettings.objects.select_for_update().first()
    if settings is None:
        PayrollSettings.objects.create()
        PayrollSettings.objects.select_for_update().first()


def create_entry(user, start: date, end: date, filters: dict | None = None, posting_date: date | None = None) -> PayrollEntry:
    """A draft entry with one pending row per employee picked. Refused when another active entry touches the same dates."""
    if end < start:
        raise EntryError('The end date is before the start date.')
    with transaction.atomic():
        _company_lock()
        clash = PayrollEntry.objects.exclude(status=PayrollEntry.STATUS_CANCELLED).filter(period_start__lte=end, period_end__gte=start).first()
        if clash is not None:
            raise EntryError(f'There is already an active payroll entry for {clash.period_start} to {clash.period_end} '
                             f'({clash.get_status_display().lower()}). Cancel it first, or pick other dates.')
        employees = entry_employees(start, end, filters)
        if not employees:
            raise EntryError('No employees match these dates and filters.')
        try:
            entry = PayrollEntry.objects.create(
                period_start=start, period_end=end, posting_date=posting_date or end, filters=_clean_filters(filters),
                total_employees=len(employees), prepared_by=user,
            )
        except IntegrityError as exc:
            raise EntryError('There is already an active payroll entry for exactly these dates.') from exc
        PayrollEntryEmployee.objects.bulk_create([PayrollEntryEmployee(entry=entry, employee=employee) for employee in employees])
        audit(user, 'payroll_entry_created', entry, {'period': f'{start}..{end}', 'employees': len(employees), 'filters': entry.filters})
    return entry


def _is_stalled(entry: PayrollEntry) -> bool:
    return entry.heartbeat_at is None or timezone.now() - entry.heartbeat_at > STALE_AFTER


def claim_for_run(entry_id, user, retry_failed: bool = False) -> PayrollEntry:
    """Move the entry to "creating" for `user`, atomically. Refused while another run is alive; a stalled run (no heartbeat for
    five minutes) may be taken over, and then continues where it stopped. `retry_failed` puts failed employees back to pending."""
    with transaction.atomic():
        entry = PayrollEntry.objects.select_for_update().get(pk=entry_id)
        if entry.status == PayrollEntry.STATUS_CREATING and not _is_stalled(entry):
            raise EntryError('Slips are already being created for this entry.')
        if entry.status not in RUNNABLE + (PayrollEntry.STATUS_CREATING,):
            raise EntryError(f'Slips cannot be created for an entry that is {entry.get_status_display().lower()}.')
        if retry_failed:
            entry.employees.filter(status=PayrollEntryEmployee.STATUS_FAILED).update(status=PayrollEntryEmployee.STATUS_PENDING, error='')
        if not entry.employees.filter(status=PayrollEntryEmployee.STATUS_PENDING).exists():
            raise EntryError('Every employee is already done. Use "retry failed" to try the failed ones again.')
        now = timezone.now()
        entry.status, entry.run_by, entry.heartbeat_at, entry.started_at, entry.finished_at = PayrollEntry.STATUS_CREATING, user, now, entry.started_at or now, None
        entry.save(update_fields=['status', 'run_by', 'heartbeat_at', 'started_at', 'finished_at', 'updated_at'])
        audit(user, 'payroll_entry_run_started', entry, {'retry_failed': retry_failed})
    return entry


def refresh_counts(entry: PayrollEntry, **extra) -> None:
    rows = entry.employees
    entry.created_count = rows.filter(status__in=(PayrollEntryEmployee.STATUS_CREATED, PayrollEntryEmployee.STATUS_SUBMITTED)).count()
    entry.failed_count = rows.filter(status=PayrollEntryEmployee.STATUS_FAILED).count()
    entry.processed_count = entry.created_count + entry.failed_count
    entry.heartbeat_at = timezone.now()
    for name, value in extra.items():
        setattr(entry, name, value)
    entry.save(update_fields=['created_count', 'failed_count', 'processed_count', 'heartbeat_at', 'updated_at', *extra])


def _reason(exc: MastersError, code: str) -> str:
    text = '; '.join(exc.problems)[:480]
    return text if text.startswith(code) else f'{code}: {text}'


def _process_row(row: PayrollEntryEmployee, entry: PayrollEntry, cache: RunCache) -> None:
    code = row.employee.employee_id or str(row.employee_id)
    row.attempts += 1
    try:
        row.slip = create_slip(row.employee, entry.period_start, entry.period_end, entry.run_by, entry.posting_date, cache=cache)
        row.status, row.error = PayrollEntryEmployee.STATUS_CREATED, ''
    except MastersError as exc:                      # a rule refused this employee (no assignment, bad formula ...): codes and reasons only
        row.status, row.error = PayrollEntryEmployee.STATUS_FAILED, _reason(exc, code)
    except Exception:                                # anything unexpected must not stop the others
        logger.exception('Payroll entry %s: unexpected error for employee %s', entry.pk, code)
        row.status, row.error = PayrollEntryEmployee.STATUS_FAILED, f'{code}: unexpected error, see the server log.'
    row.save(update_fields=['slip', 'status', 'error', 'attempts', 'updated_at'])


def process_entry(entry_id, chunk_size: int = CHUNK_SIZE) -> PayrollEntry:
    """Make a slip for every pending row of a CLAIMED entry. Safe to run again after a crash; stops quietly if cancelled."""
    entry = PayrollEntry.objects.select_related('run_by').get(pk=entry_id)
    if entry.status != PayrollEntry.STATUS_CREATING:
        return entry
    cache = RunCache.for_period(entry.period_start, entry.period_end)
    approved = Prefetch('employee__separation_requests', queryset=SeparationRequest.objects.filter(status=SEP_APPROVED),
                        to_attr='directory_approved_separations')
    pending = list(entry.employees.filter(status=PayrollEntryEmployee.STATUS_PENDING).order_by('employee__employee_id').values_list('pk', flat=True))
    for offset in range(0, len(pending), chunk_size):
        entry.refresh_from_db(fields=['status'])
        if entry.status != PayrollEntry.STATUS_CREATING:
            return entry                                # cancelled while running
        rows = PayrollEntryEmployee.objects.filter(pk__in=pending[offset:offset + chunk_size]).select_related('employee').prefetch_related(approved)
        for row in rows.order_by('employee__employee_id'):
            _process_row(row, entry, cache)
        refresh_counts(entry)
    entry.refresh_from_db(fields=['status'])
    if entry.status == PayrollEntry.STATUS_CREATING:
        refresh_counts(entry, status=PayrollEntry.STATUS_SLIPS_CREATED, finished_at=timezone.now())
        audit(entry.run_by, 'payroll_entry_slips_created', entry, {'created': entry.created_count, 'failed': entry.failed_count})
    return entry
