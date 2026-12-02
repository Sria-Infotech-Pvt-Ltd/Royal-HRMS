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
from apps.payroll.services_payroll_entry import EntryError, EntryPermissionError, SeparationOfDutiesError, refresh_counts
from apps.payroll.services_salary_masters import audit
from apps.payroll.services_salary_slip import cancel_slip, submit_slip
from apps.payroll.services_salary_slip import payroll_settings
from core.permissions import has_perm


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
        failed_count = entry.employees.filter(status=PayrollEntryEmployee.STATUS_FAILED).count()
        if failed_count and not acknowledge_failed:
            raise EntryError(f'{failed_count} employees failed and will not be paid in this run. Fix and retry them, or confirm that they are left out.')
        if failed_count:
            audit(user, 'payroll_entry_failed_acknowledged', entry, {'failed_count': failed_count, 'confirmed_at': timezone.now().isoformat()})
        accounting = payroll_settings().accounting_enabled
        if accounting:                                              # refuse BEFORE anything is submitted when a component in use has no account
            from apps.payroll.services_accounting import AccountingError, entry_slips, missing_accounts
            problems = missing_accounts(entry_slips(entry))
            if problems:
                raise AccountingError(problems)
        rows = entry.employees.filter(status=PayrollEntryEmployee.STATUS_CREATED).select_related('slip', 'slip__employee')
        for row in rows:
            if row.slip.status == SalarySlip.STATUS_DRAFT:
                submit_slip(row.slip, user)
            row.status = PayrollEntryEmployee.STATUS_SUBMITTED
            row.save(update_fields=['status', 'updated_at'])
        entry.status, entry.submitted_by, entry.submitted_at = PayrollEntry.STATUS_SUBMITTED, user, timezone.now()
        entry.save(update_fields=['status', 'submitted_by', 'submitted_at', 'updated_at'])
        audit(user, 'payroll_entry_submitted', entry, {'slips': entry.created_count, 'left_out': entry.failed_count})
        if accounting:
            from apps.payroll.services_accounting import post_accrual
            post_accrual(entry.pk, user)
    return entry


def cancel_entry(entry_id, user, reason: str) -> PayrollEntry:
    """Cancel the entry and its live slips. A reason is required; the rows and slips stay as the audit trail.
    A draft (not yet submitted) entry needs payroll.edit. A SUBMITTED entry needs payroll.approve, and the person who prepared it
    or started its slip run can never cancel it (same separation of duties as submitting)."""
    reason = (reason or '').strip()
    if not reason:
        raise EntryError('Give a reason for cancelling.')
    with transaction.atomic():
        entry = _locked(entry_id)
        if entry.status == PayrollEntry.STATUS_CANCELLED:
            raise EntryError('This entry is already cancelled.')
        if entry.status == PayrollEntry.STATUS_SUBMITTED:
            if user.pk in (entry.prepared_by_id, entry.run_by_id):
                raise SeparationOfDutiesError('You prepared this payroll entry, so someone else must cancel it once it is submitted.')
            if not has_perm(user, 'payroll.approve'):
                raise EntryPermissionError('Cancelling a submitted payroll entry needs the payroll.approve permission.')
        elif not has_perm(user, 'payroll.edit'):
            raise EntryPermissionError('Cancelling a draft payroll entry needs the payroll.edit permission.')
        from apps.payroll.services_accounting import reverse_for_entry
        reverse_for_entry(entry, user, reason)                      # the payment, then the accrual, are reversed with the same reason; nothing is deleted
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
