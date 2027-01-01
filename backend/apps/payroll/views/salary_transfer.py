"""
Dual-confirmation salary transfer.

Employee side: every payslip in the cycle must already be
EmployeePayslip.STATUS_ACKNOWLEDGED, STATUS_RESOLVED, or STATUS_PAID, or be a
sent payslip whose own query window has closed with no query raised (deemed
accepted: the employee can no longer query it) — no payslip with an
unresolved query, and none still inside its query window unacknowledged.

Employer side: HR explicitly confirms via ConfirmSalaryTransferView, only
once the employee side is satisfied. Confirming snapshots every employee's
current bank details into SalaryTransferItem rows, which are then the ONLY
source the bank-transfer file is ever generated from — never live
EmployeeProfile data — so a bank-detail change after both sides have signed
off cannot silently redirect a transfer that's already locked.
"""
import csv
import io
import logging

from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.employee_order import employee_id_order
from core.date_utils import format_date_display
from core.permissions import has_perm as _has_perm
from core.responses import error, get_client_ip, success

from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeePayslip, PayrollCycle, SalaryTransferBatch, SalaryTransferItem
from apps.payroll.services_cycle_lock import locked_cycle, separate_release_refusal
from apps.payroll.services_salary_timeline import salary_starts_after
from apps.payroll.views.shared import (
    _eligible_employees_qs,
    _is_admin,
    _resolve_user_branch,
)

logger = logging.getLogger(__name__)

_EMPLOYEE_CONFIRMED_STATUSES = [
    EmployeePayslip.STATUS_ACKNOWLEDGED,
    EmployeePayslip.STATUS_RESOLVED,
    EmployeePayslip.STATUS_PAID,
]


def _deemed_accepted(now) -> Q:
    """Sent payslips whose own query window has closed with no query raised. Raising a query moves a payslip to 'queried' and is
    refused after its query_deadline (PayslipQueryListCreateView), so the employee can no longer dispute these: silence is
    acceptance, which is what the query window promises (Payroll Rules > Employee Query Window). No deadline, no deeming."""
    return Q(status=EmployeePayslip.STATUS_SENT, query_deadline__isnull=False, query_deadline__lt=now)


def _not_ready_reason(not_ready) -> str:
    """Why these payslips still block the transfer, in words HR can act on."""
    parts = []
    waiting = not_ready.filter(status=EmployeePayslip.STATUS_SENT)
    if waiting.exists():
        closes = waiting.aggregate(latest=Max('query_deadline'))['latest']
        if closes:
            parts.append(
                f'{waiting.count()} payslip(s) are still in the employee query window, which closes on '
                f'{format_date_display(timezone.localtime(closes), "%d-%m-%Y %H:%M")}. '
                'Any not acknowledged or queried by then count as accepted.'
            )
        else:
            parts.append(f'{waiting.count()} payslip(s) are not yet acknowledged by the employee.')
    queried = not_ready.filter(status=EmployeePayslip.STATUS_QUERIED).count()
    if queried:
        parts.append(f'{queried} payslip(s) have an open query to resolve.')
    unsent = not_ready.filter(status=EmployeePayslip.STATUS_DRAFT).count()
    if unsent:
        parts.append(f'{unsent} payslip(s) have not been sent to the employee yet.')
    return ' '.join(parts) or f'{not_ready.count()} payslip(s) are not yet acknowledged by the employee.'


_NAMED_LIMIT = 5


def _missing_payslip_reason(cycle, payslip_employee_ids: set) -> str:
    """Why employees this cycle should pay but has no payslip for block the transfer; '' when there are none. Someone whose
    salary starts after the cycle is owed nothing for it, so they never hold up everyone else's pay."""
    eligible = _eligible_employees_qs(cycle)
    missing_ids = set(eligible.values_list('id', flat=True)) - payslip_employee_ids
    missing_ids -= set(salary_starts_after(missing_ids, cycle.cycle_end))
    if not missing_ids:
        return ''
    names = list(eligible.filter(pk__in=missing_ids).order_by(*employee_id_order()).values_list('full_name', flat=True))
    named = ', '.join(names[:_NAMED_LIMIT])
    more = f' and {len(names) - _NAMED_LIMIT} more' if len(names) > _NAMED_LIMIT else ''
    return (
        f'{len(missing_ids)} payroll-eligible employee(s) do not have a payslip yet: {named}{more}. '
        'Complete payroll processing for the remaining employees before confirming transfer.'
    )


def _cycle_ready_for_transfer_confirmation(cycle) -> tuple:
    """True (employee side satisfied) or (False, reason) for this cycle."""
    payslips = cycle.payslips.all()
    if not payslips.exists():
        return False, 'This cycle has no payslips generated yet.'
    missing_reason = _missing_payslip_reason(cycle, set(payslips.values_list('employee_id', flat=True)))
    if missing_reason:
        return False, missing_reason
    not_ready = payslips.exclude(status__in=_EMPLOYEE_CONFIRMED_STATUSES).exclude(_deemed_accepted(timezone.now()))
    if not_ready.exists():
        return False, _not_ready_reason(not_ready)
    return True, ''


_FINISHED_CYCLE_STATUSES = (PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED, PayrollCycle.STATUS_CANCELLED)


def _finished_cycle_refusal(cycle, action: str) -> str:
    """A paid, closed or cancelled cycle's transfer can no longer be confirmed or cancelled: that would reopen money already moved, or
    pay a cancelled run (and risk paying twice once it is replaced)."""
    if cycle.status in _FINISHED_CYCLE_STATUSES:
        return f'This cycle is {cycle.get_status_display().lower()}, so its salary transfer can no longer be {action}.'
    return ''


def _branch_scoped_or_403(request, cycle):
    """Returns an error response if a non-admin's branch doesn't match the cycle's, else None."""
    if _is_admin(request.user):
        return None
    branch_obj = _resolve_user_branch(request.user)
    if branch_obj is None or cycle.branch_id != branch_obj.pk:
        return error('You can only act on payroll for your own Company Code.', http_status=403)
    return None


class SalaryTransferStatusView(APIView):
    """GET employee-side readiness + current batch status for a cycle."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Access denied.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        denied = _branch_scoped_or_403(request, cycle)
        if denied:
            return denied

        ready, reason = _cycle_ready_for_transfer_confirmation(cycle)
        batch = SalaryTransferBatch.objects.filter(cycle=cycle).first()
        deemed = cycle.payslips.filter(_deemed_accepted(timezone.now())).count()
        # Whole-cycle figures for the Mark-as-Paid screen: its payslip list is paged, so totals summed in the browser would cover
        # one page only, and HR would confirm a smaller amount than "Mark All Paid" actually records as paid.
        totals = cycle.payslips.aggregate(payslip_count=Count('id'), total_net_pay=Sum('net_pay'))
        return success('Salary transfer status retrieved.', {
            'employee_side_ready': ready,
            'payslip_count': totals['payslip_count'],
            'total_net_pay': str(totals['total_net_pay'] or 0),
            'reason': reason,
            'deemed_accepted_count': deemed,
            'note': (f'{deemed} payslip(s) count as accepted: their query window closed without a query.' if ready and deemed else ''),
            'batch_status': batch.status if batch else None,
            'confirmed_at': batch.confirmed_at if batch else None,
            'confirmed_by': batch.confirmed_by.full_name if batch and batch.confirmed_by else None,
            'item_count': batch.items.count() if batch else 0,
        })


class ConfirmSalaryTransferView(APIView):
    """POST — employer-side confirmation. Locks a bank-detail snapshot for every payslip."""

    permission_classes = [IsAuthenticated]

    def post(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can confirm salary transfer.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        denied = _branch_scoped_or_403(request, cycle)
        if denied:
            return denied

        finished = _finished_cycle_refusal(cycle, 'confirmed')
        if finished:
            return error(finished)
        same_person = separate_release_refusal(cycle, request.user, 'confirm the salary transfer for')
        if same_person:
            return error(same_person, http_status=403)

        ready, reason = _cycle_ready_for_transfer_confirmation(cycle)
        if not ready:
            return error(reason)

        batch, _created = SalaryTransferBatch.objects.get_or_create(cycle=cycle)
        if batch.status == SalaryTransferBatch.STATUS_CONFIRMED:
            return error("This cycle's salary transfer has already been confirmed.")

        payslips = list(
            cycle.payslips.select_related('employee', 'employee__profile').order_by(*employee_id_order('employee'))
        )
        # Evidence for the audit entry: how many the employees confirmed themselves and how many were deemed accepted.
        deemed_count = cycle.payslips.filter(_deemed_accepted(timezone.now())).count()
        missing_bank_details = [
            p.employee.full_name for p in payslips
            if not getattr(p.employee, 'profile', None)
            or not p.employee.profile.account_number
            or not p.employee.profile.ifsc_code
        ]
        if missing_bank_details:
            return error(
                'The following employees have no bank account details on file: '
                + ', '.join(missing_bank_details)
            )

        with transaction.atomic():
            cycle = locked_cycle(cycle.pk)  # a cancel or mark-paid running at the same moment must not slip past the check above
            finished = _finished_cycle_refusal(cycle, 'confirmed')
            if finished:
                return error(finished)
            batch.items.all().delete()
            items = [
                SalaryTransferItem(
                    batch=batch,
                    payslip=payslip,
                    employee=payslip.employee,
                    account_holder_name=(
                        payslip.employee.profile.account_holder_name or payslip.employee.full_name
                    ),
                    account_number=payslip.employee.profile.account_number,
                    ifsc_code=payslip.employee.profile.ifsc_code,
                    bank_name=payslip.employee.profile.bank_name,
                    amount=payslip.net_pay,
                )
                for payslip in payslips
            ]
            SalaryTransferItem.objects.bulk_create(items)
            batch.status = SalaryTransferBatch.STATUS_CONFIRMED
            batch.confirmed_at = timezone.now()
            batch.confirmed_by = request.user
            batch.cancelled_at = None
            batch.cancelled_by = None
            batch.cancellation_reason = ''
            batch.save(update_fields=[
                'status', 'confirmed_at', 'confirmed_by',
                'cancelled_at', 'cancelled_by', 'cancellation_reason', 'updated_at',
            ])
            # The audit entry is part of the same transaction: a confirmed transfer without its trail cannot exist.
            total_amount = sum((i.amount for i in items), start=payslips[0].net_pay * 0)
            AuditLog.objects.create(
                user=request.user, action='salary_transfer_confirmed', module='payroll',
                object_id=str(batch.id),
                changes={
                    'cycle': str(cycle.id), 'employee_count': len(items),
                    'total_amount': str(total_amount),
                    'confirmed_by_employee_count': len(items) - deemed_count,
                    'deemed_accepted_after_query_window_count': deemed_count,
                },
                branch=cycle.branch.branch_name if cycle.branch else '',
                ip_address=get_client_ip(request),
            )
        logger.info(
            'Salary transfer confirmed for cycle %s by %s (%d employees)',
            cycle.id, request.user.email, len(items),
        )
        return success('Salary transfer confirmed and locked.', {
            'batch_id': str(batch.id), 'employee_count': len(items),
        })


class CancelSalaryTransferView(APIView):
    """POST — cancel a confirmed-but-not-yet-transferred batch (e.g. a mistake found before download)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can cancel a salary transfer.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        denied = _branch_scoped_or_403(request, cycle)
        if denied:
            return denied

        finished = _finished_cycle_refusal(cycle, 'cancelled')
        if finished:
            return error(finished)

        batch = SalaryTransferBatch.objects.filter(cycle=cycle).first()
        if not batch or batch.status != SalaryTransferBatch.STATUS_CONFIRMED:
            return error('There is no confirmed salary transfer to cancel for this cycle.')
        if batch.file_generated_at:
            return error(
                'The transfer file has already been downloaded for this batch. '
                'Cancel the transfer with your bank directly, then contact an administrator.'
            )

        reason = (request.data.get('reason') or '').strip()
        if not reason:
            return error('A cancellation reason is required.')

        with transaction.atomic():
            cycle = locked_cycle(cycle.pk)
            finished = _finished_cycle_refusal(cycle, 'cancelled')
            if finished:
                return error(finished)
            batch = SalaryTransferBatch.objects.select_for_update().get(pk=batch.pk)
            if batch.status != SalaryTransferBatch.STATUS_CONFIRMED or batch.file_generated_at:
                return error('This salary transfer changed while you were cancelling it. Refresh and check its status.')
            batch.status = SalaryTransferBatch.STATUS_CANCELLED
            batch.cancelled_at = timezone.now()
            batch.cancelled_by = request.user
            batch.cancellation_reason = reason
            batch.save(update_fields=['status', 'cancelled_at', 'cancelled_by', 'cancellation_reason', 'updated_at'])
            AuditLog.objects.create(
                user=request.user, action='salary_transfer_cancelled', module='payroll',
                object_id=str(batch.id), changes={'cycle': str(cycle.id), 'reason': reason},
                branch=cycle.branch.branch_name if cycle.branch else '',
                ip_address=get_client_ip(request),
            )
        return success('Salary transfer cancelled.')


class SalaryTransferFileDownloadView(APIView):
    """
    GET — generates the bank bulk-transfer CSV from the locked
    SalaryTransferItem snapshot only. Never re-reads live EmployeeProfile
    data, and never writes the file to disk/storage — built in-memory and
    streamed directly as the response.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can download the transfer file.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        denied = _branch_scoped_or_403(request, cycle)
        if denied:
            return denied

        if cycle.status in (PayrollCycle.STATUS_CANCELLED, PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED):
            return error(f'This cycle is {cycle.get_status_display().lower()}, so its transfer file can no longer be downloaded.')

        batch = SalaryTransferBatch.objects.filter(cycle=cycle).first()
        if not batch or batch.status != SalaryTransferBatch.STATUS_CONFIRMED:
            return error('Salary transfer must be confirmed before the file can be downloaded.')

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            'Employee ID', 'Beneficiary Name', 'Account Number', 'IFSC Code',
            'Bank Name', 'Amount', 'Transfer Mode',
        ])
        for item in batch.items.select_related('employee').order_by(*employee_id_order('employee')):
            writer.writerow([
                item.employee.employee_id or '',
                item.account_holder_name,
                item.account_number,
                item.ifsc_code,
                item.bank_name,
                f'{item.amount:.2f}',
                'NEFT',
            ])

        with transaction.atomic():
            cycle = locked_cycle(cycle.pk)
            if cycle.status in (PayrollCycle.STATUS_CANCELLED, PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED):
                return error(f'This cycle is {cycle.get_status_display().lower()}, so its transfer file can no longer be downloaded.')
            batch.file_generated_at = timezone.now()
            batch.file_generated_by = request.user
            batch.save(update_fields=['file_generated_at', 'file_generated_by', 'updated_at'])
            AuditLog.objects.create(
                user=request.user, action='salary_transfer_file_downloaded', module='payroll',
                object_id=str(batch.id),
                changes={'cycle': str(cycle.id), 'employee_count': batch.items.count()},
                branch=cycle.branch.branch_name if cycle.branch else '',
                ip_address=get_client_ip(request),
            )
        logger.info('Salary transfer file downloaded for cycle %s by %s', cycle.id, request.user.email)

        response = HttpResponse(buf.getvalue(), content_type='text/csv')
        response['Content-Disposition'] = (
            f'attachment; filename="salary_transfer_{cycle.cycle_start}_{cycle.id}.csv"'
        )
        return response
