"""Dispatch on the Payslips step: a cycle's draft payslips are published to their employees and the employee query window opens.

Every draft payslip of the cycle is marked sent with its query deadline, the cycle moves to "query window open" and each employee
gets an in-app notice. Each payslip PDF is then emailed on a background thread (notifications.py), but only while payslip emails
are switched on (settings.PAYSLIP_EMAIL_ENABLED). They are switched off for now, a temporary business decision: dispatch then
emails nobody and stamps each payslip's email_skipped_at, so the Payslips step shows those emails as skipped (never as sent), and
switching emails back on later never sends them. Everything else about dispatch, the query window included, is unchanged.

The cycle row is locked for the whole dispatch: a second click (a double click, another tab) waits, then finds the cycle already
dispatched and is refused, so no employee is notified or emailed twice.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeePayslip, PayrollCycle, PayrollSettings
from apps.payroll.notifications import notify_payslips_dispatched
from apps.payroll.services_committee import dispatch_block_reason
from apps.payroll.services_payroll_validation import blocking_message
from apps.payroll.services_payslip_email import payslip_emails_enabled

# Used only when Payroll Rules have never been saved (no PayrollSettings row): the model's own default.
DEFAULT_QUERY_WINDOW_HOURS = 24
_DISPATCHED_STATUSES = (PayrollCycle.STATUS_QUERY_WINDOW_OPEN, PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED)


class DispatchRefused(Exception):
    """The cycle cannot be dispatched now. The message says why; `http_status` is the status to answer with."""

    def __init__(self, message: str, http_status: int = 400):
        super().__init__(message)
        self.http_status = http_status


@dataclass(frozen=True)
class DispatchResult:
    payslip_count: int
    query_deadline: datetime
    is_emailed: bool


def dispatch_payslips(cycle_pk, user, ip_address: str) -> DispatchResult:
    """Publish the cycle's draft payslips and open its query window, all in one transaction. Raises DispatchRefused."""
    with transaction.atomic():
        cycle = PayrollCycle.objects.select_for_update().get(pk=cycle_pk)
        _check_dispatchable(cycle)
        now = timezone.now()
        deadline = now + timedelta(hours=_query_window_hours())
        is_emailed = payslip_emails_enabled()
        payslip_ids = list(cycle.payslips.filter(status=EmployeePayslip.STATUS_DRAFT).values_list('id', flat=True))
        EmployeePayslip.objects.filter(pk__in=payslip_ids).update(
            status=EmployeePayslip.STATUS_SENT, sent_at=now, query_deadline=deadline,
            # Emails switched off: recorded on each payslip, so it never shows as emailed and is never emailed later.
            email_skipped_at=None if is_emailed else now,
        )
        cycle.status = PayrollCycle.STATUS_QUERY_WINDOW_OPEN
        cycle.query_window_closes_at = deadline
        cycle.save(update_fields=['status', 'query_window_closes_at', 'updated_at'])
        _record_dispatch(cycle, user, ip_address, len(payslip_ids), deadline, is_emailed)
        # Each employee: an in-app notice now and, while payslip emails are on, their payslip PDF by email once this commits.
        notify_payslips_dispatched(payslip_ids)
    return DispatchResult(payslip_count=len(payslip_ids), query_deadline=deadline, is_emailed=is_emailed)


def _check_dispatchable(cycle) -> None:
    if cycle.status in _DISPATCHED_STATUSES:
        raise DispatchRefused('These payslips have already been dispatched.', http_status=409)
    if cycle.status != PayrollCycle.STATUS_PAYSLIPS_GENERATED:
        raise DispatchRefused('Payslips must be generated before dispatching.')
    # Payroll committee (L1) gate: the only way out of payslips_generated, so the salary transfer and "mark as paid" are gated by
    # it too (services_committee.py).
    committee_block = dispatch_block_reason(cycle)
    if committee_block:
        raise DispatchRefused(committee_block, http_status=409)
    # Calculation gate: outdated payslips, engine errors and figures that do not reconcile (services_payroll_validation).
    calculation_block = blocking_message(cycle)
    if calculation_block:
        raise DispatchRefused(calculation_block, http_status=409)


def _query_window_hours() -> int:
    settings_obj = PayrollSettings.objects.first()
    return settings_obj.employee_query_window_hours if settings_obj else DEFAULT_QUERY_WINDOW_HOURS


def _record_dispatch(cycle, user, ip_address, payslip_count, deadline, is_emailed) -> None:
    AuditLog.objects.create(
        user=user, action='payslips_dispatched', module='payroll', object_id=str(cycle.id),
        branch=cycle.branch.branch_name if cycle.branch else '',
        changes={
            'payslip_count': payslip_count, 'query_deadline': deadline.isoformat(),
            'emailed_with_pdf_attached': is_emailed,
            # The trail says the employees were deliberately not emailed (PAYSLIP_EMAIL_ENABLED off), not that an email failed.
            'email_skipped': not is_emailed,
        },
        ip_address=ip_address,
    )
