"""
Payroll Entry: submit, cancel and the money summary.

Maker-checker: whoever prepared the entry, or started its slip creation, can NEVER submit it. That is enforced here (the service),
not only in the screen, and it applies to superusers too. Submitting also needs the payroll.approve permission (checked by the view).
Cancelling keeps everything: the entry and its slips are marked cancelled with who and when, and nothing is deleted.
"""
from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.payroll.models_payroll_entry import PayrollEntry, PayrollEntryEmployee
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_payroll_entry import EntryError, SeparationOfDutiesError, refresh_counts
from apps.payroll.services_salary_masters import audit
from apps.payroll.services_salary_slip import cancel_slip, submit_slip


def _locked(entry_id) -> PayrollEntry:
    return PayrollEntry.objects.select_for_update().get(pk=entry_id)


def submit_entry(entry_id, user, acknowledge_failed: bool = False) -> PayrollEntry:
    """Submit every draft slip of the entry. Refused for the preparer, and while some employees failed unless acknowledged."""
    with transaction.atomic():
        entry = _locked(entry_id)
        if user.pk in (entry.prepared_by_id, entry.run_by_id):
            raise SeparationOfDutiesError('You prepared this payroll entry, so someone else must submit it.')
        if entry.status != PayrollEntry.STATUS_SLIPS_CREATED:
            raise EntryError(f'Only an entry whose slips are created can be submitted. This one is {entry.get_status_display().lower()}.')
        if entry.employees.filter(status=PayrollEntryEmployee.STATUS_PENDING).exists():
            raise EntryError('Some employees have not been processed yet.')
        if entry.employees.filter(status=PayrollEntryEmployee.STATUS_FAILED).exists() and not acknowledge_failed:
            raise EntryError('Some employees failed. Fix and retry them, or confirm that they are left out of this payroll.')
        rows = entry.employees.filter(status=PayrollEntryEmployee.STATUS_CREATED).select_related('slip', 'slip__employee')
        for row in rows:
            if row.slip.status == SalarySlip.STATUS_DRAFT:
                submit_slip(row.slip, user)
            row.status = PayrollEntryEmployee.STATUS_SUBMITTED
            row.save(update_fields=['status', 'updated_at'])
        entry.status, entry.submitted_by, entry.submitted_at = PayrollEntry.STATUS_SUBMITTED, user, timezone.now()
        entry.save(update_fields=['status', 'submitted_by', 'submitted_at', 'updated_at'])
        audit(user, 'payroll_entry_submitted', entry, {'slips': entry.created_count, 'left_out': entry.failed_count})
    return entry


def cancel_entry(entry_id, user, reason: str) -> PayrollEntry:
    """Cancel the entry and its live slips. A reason is required; the rows and slips stay as the audit trail."""
    reason = (reason or '').strip()
    if not reason:
        raise EntryError('Give a reason for cancelling.')
    with transaction.atomic():
        entry = _locked(entry_id)
        if entry.status == PayrollEntry.STATUS_CANCELLED:
            raise EntryError('This entry is already cancelled.')
        rows = entry.employees.exclude(slip__isnull=True).select_related('slip', 'slip__employee')
        for row in rows:
            if row.slip.status != SalarySlip.STATUS_CANCELLED:
                cancel_slip(row.slip, user)
        entry.employees.update(status=PayrollEntryEmployee.STATUS_CANCELLED)
        entry.status, entry.cancelled_by, entry.cancelled_at, entry.cancel_reason = PayrollEntry.STATUS_CANCELLED, user, timezone.now(), reason[:300]
        entry.save(update_fields=['status', 'cancelled_by', 'cancelled_at', 'cancel_reason', 'updated_at'])
        audit(user, 'payroll_entry_cancelled', entry, {'reason': entry.cancel_reason})
    return entry


def entry_summary(entry: PayrollEntry) -> dict:
    """Headcount and totals over the entry's live slips. Money: only show this to people who hold payroll.view."""
    slips = SalarySlip.objects.filter(entry_rows__entry=entry).exclude(status=SalarySlip.STATUS_CANCELLED)
    totals = slips.aggregate(gross=Sum('gross_pay'), deductions=Sum('total_deduction'), net=Sum('net_pay'))
    zero = Decimal('0')
    return {
        'headcount': slips.count(),
        'total_gross': totals['gross'] or zero,
        'total_deductions': totals['deductions'] or zero,
        'total_net': totals['net'] or zero,
    }


__all__ = ['submit_entry', 'cancel_entry', 'entry_summary', 'refresh_counts']
