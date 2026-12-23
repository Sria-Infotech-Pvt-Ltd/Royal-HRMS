"""
Bank transfer file for a submitted Payroll Entry (shadow mode: the file is made but nothing is sent to any bank).

  validate_template  a template is data: ordered columns (header + one of a fixed list of sources), a date format and a file type
  payable_rows       who is paid: withheld slips, slips with no net pay and people with no bank details are LEFT OUT (counted by reason, never named)
  preview            the same rows with the account number MASKED (last four digits) for the screen
  generate           makes the file; needs payroll.approve (the view checks); the full account number appears ONLY inside the file. The file is not stored:
                     only who, when, how many, the total and a checksum are. Every generation and download is audit-logged without any account number.
  download           renders the file again and checks it still matches the checksum made at generation (if bank details changed, generate a new version)
"""
from __future__ import annotations

import csv
import hashlib
import io
from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.accounts.models import EmployeeProfile
from apps.payroll.models_accounting import SlipBankFile, SlipBankTemplate
from apps.payroll.models_payroll_entry import PayrollEntry
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_accounting import entry_slips
from apps.payroll.services_salary_masters import MastersError, audit
from core.masking import mask_account

SOURCES = ('serial', 'employee_code', 'employee_name', 'account_number', 'ifsc', 'bank_name', 'account_holder', 'amount', 'narration', 'pay_date', 'entry_reference')
FILE_NAME_FIELDS = {'period', 'version', 'code'}
ZERO = Decimal('0')


class BankFileError(MastersError):
    """A template or file request that cannot go ahead."""


def validate_template(columns, date_format: str, file_type: str, file_name_pattern: str) -> list:
    problems = []
    if not isinstance(columns, list) or not columns:
        problems.append('Add at least one column.')
        columns = []
    if len(columns) > 30:
        problems.append('A template can have at most 30 columns.')
    for number, column in enumerate(columns, start=1):
        if not isinstance(column, dict) or not str(column.get('header', '')).strip() or len(str(column.get('header', ''))) > 60:
            problems.append(f'Column {number}: the header must be 1 to 60 characters.')
        if not isinstance(column, dict) or column.get('source') not in SOURCES:
            problems.append(f'Column {number}: the source must be one of {", ".join(SOURCES)}.')
    try:
        date(2026, 4, 30).strftime(date_format)
        if '%' not in date_format:
            raise ValueError
    except (ValueError, TypeError):
        problems.append('The date format is not valid (for example %d-%m-%Y).')
    if file_type not in (SlipBankTemplate.FILE_CSV, SlipBankTemplate.FILE_TXT):
        problems.append('The file type must be csv or txt.')
    try:
        file_name_pattern.format(period='2026-04', version=1, code='X')
    except (KeyError, IndexError, ValueError):
        problems.append(f'The file name may only use {", ".join("{" + name + "}" for name in sorted(FILE_NAME_FIELDS))}.')
    return problems


def _profiles(slips) -> dict:
    return {profile.user_id: profile for profile in EmployeeProfile.objects.filter(user_id__in=[slip.employee_id for slip in slips])}


def payable_rows(entry: PayrollEntry) -> tuple:
    """(rows, excluded counts). Rows carry what a template may use; the account number is full here and must be masked before it leaves the file."""
    slips = list(entry_slips(entry))
    profiles = _profiles(slips)
    rows, excluded = [], {'withheld': 0, 'no_net_pay': 0, 'no_bank_details': 0}
    for slip in sorted(slips, key=lambda item: (len(item.employee.employee_id or ''), item.employee.employee_id or '')):
        profile = profiles.get(slip.employee_id)
        if slip.status == SalarySlip.STATUS_WITHHELD:
            excluded['withheld'] += 1
        elif slip.rounded_total <= 0:
            excluded['no_net_pay'] += 1
        elif profile is None or not profile.account_number or not profile.ifsc_code:
            excluded['no_bank_details'] += 1
        else:
            rows.append({'slip': slip, 'profile': profile, 'amount': slip.rounded_total})
    return rows, excluded


def _cell(source: str, number: int, row: dict, entry, template) -> str:
    slip, profile = row['slip'], row['profile']
    values = {
        'serial': str(number), 'employee_code': slip.employee.employee_id, 'employee_name': slip.employee.full_name, 'account_number': profile.account_number,
        'ifsc': profile.ifsc_code, 'bank_name': profile.bank_name, 'account_holder': profile.account_holder_name or slip.employee.full_name,
        'amount': f'{row["amount"]:.2f}', 'narration': f'Salary {entry.period_start:%b %Y}', 'pay_date': entry.posting_date.strftime(template.date_format),
        'entry_reference': f'PE-{entry.period_start:%Y%m%d}',
    }
    return values[source]


def render(template: SlipBankTemplate, entry: PayrollEntry, rows: list) -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=',' if template.file_type == SlipBankTemplate.FILE_CSV else '|', lineterminator='\r\n')
    if template.include_header:
        writer.writerow([column['header'] for column in template.columns])
    for number, row in enumerate(rows, start=1):
        writer.writerow([_cell(column['source'], number, row, entry, template) for column in template.columns])
    return out.getvalue()


def _require_submitted(entry: PayrollEntry) -> None:
    if entry.status != PayrollEntry.STATUS_SUBMITTED:
        raise BankFileError(f'A bank file can only be made for a submitted entry. This one is {entry.get_status_display().lower()}.')


def preview(entry: PayrollEntry, template: SlipBankTemplate) -> dict:
    """What would be in the file, with account numbers masked; nothing is generated."""
    rows, excluded = payable_rows(entry)
    return {
        'template': template.code, 'count': len(rows), 'total': sum((row['amount'] for row in rows), ZERO), 'excluded': excluded,
        'rows': [{'serial': number, 'employee_code': row['slip'].employee.employee_id, 'account': mask_account(row['profile'].account_number),
                  'ifsc': mask_account(row['profile'].ifsc_code), 'amount': row['amount']} for number, row in enumerate(rows, start=1)],
    }


@transaction.atomic
def generate(entry_id, template_id, user, reason: str = '') -> tuple:
    """(SlipBankFile, file text). A new version each time; making another version of the same entry needs a reason."""
    entry = PayrollEntry.objects.select_for_update().get(pk=entry_id)
    _require_submitted(entry)
    template = SlipBankTemplate.objects.get(pk=template_id, is_active=True)
    rows, excluded = payable_rows(entry)
    if not rows:
        raise BankFileError('Nobody is payable by bank transfer in this entry.')
    previous = SlipBankFile.objects.filter(entry=entry, template=template).count()
    if previous and not (reason or '').strip():
        raise BankFileError('Give a reason for making another version of this bank file.')
    content = render(template, entry, rows)
    version = previous + 1
    name = template.file_name_pattern.format(period=f'{entry.period_start:%Y-%m}', version=version, code=template.code)
    record = SlipBankFile.objects.create(entry=entry, template=template, version=version, file_name=name, row_count=len(rows),
                                         total_amount=sum((row['amount'] for row in rows), ZERO), excluded=excluded,
                                         checksum=hashlib.sha256(content.encode('utf-8')).hexdigest(), reason=(reason or '')[:300], generated_by=user)
    audit(user, 'payroll_bank_file_generated', record, {'entry': str(entry.pk), 'template': template.code, 'version': version, 'rows': len(rows), 'excluded': excluded})
    return record, content


def download(file_id, user) -> tuple:
    """(file name, text) rendered again; refused if it no longer matches what was generated."""
    record = SlipBankFile.objects.select_related('entry', 'template').get(pk=file_id)
    rows, _excluded = payable_rows(record.entry)
    content = render(record.template, record.entry, rows)
    if hashlib.sha256(content.encode('utf-8')).hexdigest() != record.checksum:
        raise BankFileError('Slips or bank details changed since this file was made. Generate a new version.')
    audit(user, 'payroll_bank_file_downloaded', record, {'entry': str(record.entry_id), 'version': record.version})
    return record.file_name, content
