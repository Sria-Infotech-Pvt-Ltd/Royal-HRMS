"""
Reconciliation of one submitted Payroll Entry: the payroll register's net pay, the journal's Payroll Payable and the bank file must agree.

  register net      sum of every live slip's rounded total
  payable           the accrual journal's Payroll Payable credit (nothing posted yet is shown as "not posted", not as a mismatch)
  paid by bank      register net less the withheld slips = what the bank file holds when everyone is paid; people with no bank details are left out of
                    the file and show up here as a shortfall, named by count and reason
Each check says OK or MISMATCH and shows both sides, so the gap is plain.
"""
from __future__ import annotations

from decimal import Decimal

from apps.payroll.models_accounting import PayrollJournal, SlipBankFile
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_accounting import entry_slips
from apps.payroll.services_slip_bank import payable_rows

ZERO = Decimal('0')


def _check(name: str, left_label: str, left, right_label: str, right) -> dict:
    if left is None or right is None:
        return {'name': name, 'status': 'not_available', 'left_label': left_label, 'left': left, 'right_label': right_label, 'right': right, 'difference': None}
    return {'name': name, 'status': 'ok' if left == right else 'mismatch', 'left_label': left_label, 'left': left, 'right_label': right_label, 'right': right,
            'difference': left - right}


def reconcile(entry) -> dict:
    slips = list(entry_slips(entry))
    register_net = sum((slip.rounded_total for slip in slips), ZERO)
    withheld = sum((slip.rounded_total for slip in slips if slip.status == SalarySlip.STATUS_WITHHELD), ZERO)
    accrual = PayrollJournal.objects.filter(entry=entry, kind=PayrollJournal.KIND_ACCRUAL, status=PayrollJournal.STATUS_POSTED).first()
    payment = PayrollJournal.objects.filter(entry=entry, kind=PayrollJournal.KIND_PAYMENT, status=PayrollJournal.STATUS_POSTED).first()
    payable = None if accrual is None else sum((line.credit for line in accrual.lines.all() if line.narration == 'Net pay payable'), ZERO)
    rows, excluded = payable_rows(entry)
    bank_total = sum((row['amount'] for row in rows), ZERO)
    last_file = SlipBankFile.objects.filter(entry=entry).first()
    checks = [
        _check('Register net pay = journal Payroll Payable', 'Register net pay', register_net, 'Payroll Payable (accrual)', payable),
        _check('Register net pay less withheld = bank file total', 'Register net less withheld', register_net - withheld, 'Bank file total (payable now)', bank_total),
        _check('Payment journal = bank file total', 'Payment journal', None if payment is None else payment.total_debit, 'Bank file total (payable now)', bank_total),
    ]
    if last_file is not None:
        checks.append(_check('Last generated bank file = bank file total now', 'Last generated file', last_file.total_amount, 'Bank file total (payable now)', bank_total))
    return {'entry': str(entry.pk), 'register_net': register_net, 'withheld': withheld, 'bank_total': bank_total, 'left_out_of_bank_file': excluded,
            'checks': checks, 'all_ok': all(check['status'] in ('ok', 'not_available') for check in checks)
                                         and not any(check['status'] == 'mismatch' for check in checks)}
