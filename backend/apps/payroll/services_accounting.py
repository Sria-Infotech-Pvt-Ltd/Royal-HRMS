"""
Accounting for a submitted Payroll Entry (shadow mode: journals are records to export, nothing posts to a real ledger).

  missing_accounts   what stops a journal: components in use with no account, and the Payroll Payable / Rounding accounts
  post_accrual       Dr expense (each earning), Cr liability (each deduction), Cr Payroll Payable (net pay, i.e. each slip's rounded total),
                     plus one rounding line when rounding makes net pay differ from earnings less deductions. Debits must equal credits or nothing posts.
  post_payment       Dr Payroll Payable, Cr Bank for the slips that are paid (withheld slips are left payable)
  reverse_journal    a mirror entry with the debits and credits swapped and a reason; the original stays, marked reversed
  reverse_for_entry  cancelling an entry reverses its payment, then its accrual
Mapping rows are the existing GLMapping table: for an earning the DEBIT account is the expense account, for a deduction the CREDIT account is the liability.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.payroll.models import GLMapping, PayrollSettings
from apps.payroll.models_accounting import PayrollJournal, PayrollJournalLine
from apps.payroll.models_payroll_entry import PayrollEntry
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_salary_masters import MastersError, audit
from apps.payroll.services_salary_slip import payroll_settings

logger = logging.getLogger(__name__)
ZERO = Decimal('0')
UNASSIGNED = 'Unassigned'


class AccountingError(MastersError):
    """The journal cannot be posted or reversed (the reasons are in `problems`)."""


def entry_slips(entry: PayrollEntry):
    return SalarySlip.objects.filter(entry_rows__entry=entry).exclude(status=SalarySlip.STATUS_CANCELLED).select_related('employee').prefetch_related('lines')


def _mappings() -> dict:
    return {row.component_code: row for row in GLMapping.objects.filter(is_active=True, legal_entity__isnull=True)}


def account_for(mapping, group: str) -> str:
    if mapping is None:
        return ''
    return (mapping.debit_account_code if group == 'earning' else mapping.credit_account_code) or ''


def _counted_lines(slips):
    for slip in slips:
        for line in slip.lines.all():
            if not line.is_statistical and line.amount != 0:
                yield slip, line


def rounding_difference(slips) -> Decimal:
    return sum((slip.rounded_total - slip.net_pay for slip in slips), ZERO)


def missing_accounts(slips, settings: PayrollSettings | None = None) -> list:
    """Plain-language list of what has no account yet (empty = ready to post)."""
    settings, mappings, missing = settings or payroll_settings(), _mappings(), []
    seen = set()
    for _slip, line in _counted_lines(slips):
        key = (line.component_code, line.group)
        if key not in seen and not account_for(mappings.get(line.component_code), line.group):
            seen.add(key)
            missing.append(f'{line.component_code}: no {"expense" if line.group == "earning" else "liability"} account')
    if not settings.payroll_payable_account:
        missing.append('Payroll Payable account is not set')
    if rounding_difference(slips) != 0 and not settings.rounding_account_code:
        missing.append('Rounding account is not set (net pay is rounded)')
    return sorted(missing)


def _centre(slip, group_by: str) -> str:
    if group_by == 'department':
        return slip.employee.department or UNASSIGNED
    if group_by == 'branch':
        return slip.employee.branch or UNASSIGNED
    return ''


def build_accrual_lines(slips, settings, group_by: str) -> list:
    """[{account, cost_centre, debit, credit, narration}] with equal debit and credit totals."""
    mappings, buckets = _mappings(), defaultdict(Decimal)
    for slip, line in _counted_lines(slips):
        account = account_for(mappings[line.component_code], line.group)
        side = 'debit' if line.group == 'earning' else 'credit'
        buckets[(side, account, _centre(slip, group_by), line.component_code)] += line.amount
    for slip in slips:
        buckets[('credit', settings.payroll_payable_account, _centre(slip, group_by), 'NET')] += slip.rounded_total
        shortfall = slip.rounded_total - slip.net_pay
        if shortfall != 0:
            side = 'credit' if shortfall < 0 else 'debit'                  # paying less than calculated leaves a credit; paying more, a debit
            buckets[(side, settings.rounding_account_code, _centre(slip, group_by), 'ROUNDING')] += abs(shortfall)
    lines = []
    for (side, account, centre, code), amount in sorted(buckets.items(), key=lambda item: (item[0][0] != 'debit', item[0][1], item[0][2], item[0][3])):
        text = {'NET': 'Net pay payable', 'ROUNDING': 'Net pay rounding'}.get(code, code)
        lines.append({'account': account, 'cost_centre': centre, 'debit': amount if side == 'debit' else ZERO, 'credit': amount if side == 'credit' else ZERO,
                      'narration': text})
    return lines


def _reference(entry, kind: str) -> str:
    count = PayrollJournal.objects.filter(entry=entry, kind=kind).count() + 1
    return f'PE-{entry.period_start:%Y%m%d}-{kind[:4].upper()}-{count}'


def _store(entry, kind, lines, user, group_by, posting_date, reversal_of=None, reason='') -> PayrollJournal:
    debit, credit = sum((line['debit'] for line in lines), ZERO), sum((line['credit'] for line in lines), ZERO)
    if debit != credit:
        raise AccountingError('Debits and credits do not agree, so nothing was posted. Check the mappings and the slips.')
    try:
        journal = PayrollJournal.objects.create(entry=entry, kind=kind, reference=_reference(entry, kind), posting_date=posting_date, group_by=group_by,
                                                total_debit=debit, total_credit=credit, reversal_of=reversal_of, reason=reason[:300], posted_by=user)
    except IntegrityError as exc:
        raise AccountingError(f'A {kind} journal is already posted for this entry.') from exc
    PayrollJournalLine.objects.bulk_create([
        PayrollJournalLine(journal=journal, account_code=line['account'], cost_centre=line['cost_centre'], debit=line['debit'], credit=line['credit'],
                           narration=line['narration'], order=index) for index, line in enumerate(lines)])
    audit(user, f'payroll_journal_{kind}', journal, {'entry': str(entry.pk), 'lines': len(lines)})
    return journal


@transaction.atomic
def post_accrual(entry_id, user, group_by: str | None = None) -> PayrollJournal:
    entry = PayrollEntry.objects.select_for_update().get(pk=entry_id)
    if entry.status != PayrollEntry.STATUS_SUBMITTED:
        raise AccountingError(f'Only a submitted payroll entry can be accrued. This one is {entry.get_status_display().lower()}.')
    if PayrollJournal.objects.filter(entry=entry, kind=PayrollJournal.KIND_ACCRUAL, status=PayrollJournal.STATUS_POSTED).exists():
        raise AccountingError('The accrual is already posted for this entry.')
    settings, slips = payroll_settings(), list(entry_slips(entry))
    group_by = group_by or settings.journal_group_by
    if not slips:
        raise AccountingError('This entry has no slips to post.')
    problems = missing_accounts(slips, settings)
    if problems:
        raise AccountingError(problems)
    return _store(entry, PayrollJournal.KIND_ACCRUAL, build_accrual_lines(slips, settings, group_by), user, group_by, entry.posting_date)


def paid_slips(entry) -> list:
    return [slip for slip in entry_slips(entry) if slip.status != SalarySlip.STATUS_WITHHELD and slip.rounded_total > 0]


@transaction.atomic
def post_payment(entry_id, user) -> PayrollJournal:
    entry = PayrollEntry.objects.select_for_update().get(pk=entry_id)
    if not PayrollJournal.objects.filter(entry=entry, kind=PayrollJournal.KIND_ACCRUAL, status=PayrollJournal.STATUS_POSTED).exists():
        raise AccountingError('Post the accrual before the payment entry.')
    settings = payroll_settings()
    problems = [text for flag, text in ((not settings.payroll_payable_account, 'Payroll Payable account is not set'), (not settings.bank_account_code, 'Bank account is not set')) if flag]
    if problems:
        raise AccountingError(problems)
    total = sum((slip.rounded_total for slip in paid_slips(entry)), ZERO)
    if total <= 0:
        raise AccountingError('Nothing is payable: every slip is withheld or has no net pay.')
    lines = [{'account': settings.payroll_payable_account, 'cost_centre': '', 'debit': total, 'credit': ZERO, 'narration': 'Net pay paid'},
             {'account': settings.bank_account_code, 'cost_centre': '', 'debit': ZERO, 'credit': total, 'narration': 'Net pay paid'}]
    return _store(entry, PayrollJournal.KIND_PAYMENT, lines, user, 'none', timezone.localdate())


@transaction.atomic
def reverse_journal(journal_id, user, reason: str) -> PayrollJournal:
    reason = (reason or '').strip()
    if not reason:
        raise AccountingError('Give a reason for the reversal.')
    original = PayrollJournal.objects.select_for_update().get(pk=journal_id)
    if original.kind not in (PayrollJournal.KIND_ACCRUAL, PayrollJournal.KIND_PAYMENT) or original.status != PayrollJournal.STATUS_POSTED:
        raise AccountingError('Only a posted accrual or payment can be reversed.')
    if original.kind == PayrollJournal.KIND_ACCRUAL and PayrollJournal.objects.filter(entry=original.entry, kind=PayrollJournal.KIND_PAYMENT, status=PayrollJournal.STATUS_POSTED).exists():
        raise AccountingError('Reverse the payment entry first, then the accrual.')
    lines = [{'account': line.account_code, 'cost_centre': line.cost_centre, 'debit': line.credit, 'credit': line.debit, 'narration': f'Reversal: {line.narration}'[:300]}
             for line in original.lines.all()]
    kind = PayrollJournal.KIND_ACCRUAL_REVERSAL if original.kind == PayrollJournal.KIND_ACCRUAL else PayrollJournal.KIND_PAYMENT_REVERSAL
    reversal = _store(original.entry, kind, lines, user, original.group_by, timezone.localdate(), reversal_of=original, reason=reason)
    original.status = PayrollJournal.STATUS_REVERSED
    original.save(update_fields=['status', 'updated_at'])
    audit(user, 'payroll_journal_reversed', original, {'reason': reason[:300], 'reversal': str(reversal.pk)})
    return reversal


def reverse_for_entry(entry: PayrollEntry, user, reason: str) -> None:
    """Called when an entry is cancelled: payment first, then accrual. Nothing is deleted."""
    for kind in (PayrollJournal.KIND_PAYMENT, PayrollJournal.KIND_ACCRUAL):
        journal = PayrollJournal.objects.filter(entry=entry, kind=kind, status=PayrollJournal.STATUS_POSTED).first()
        if journal is not None:
            reverse_journal(journal.pk, user, reason)
