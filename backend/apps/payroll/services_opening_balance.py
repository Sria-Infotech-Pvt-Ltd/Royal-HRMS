"""
Opening balances (year-to-date figures at go-live): import, validation report, maker-checker approval, and the lookup the tax projection uses.

Import sources
  CSV   columns: employee_code, taxable_earnings, tds_deducted, exemptions, previous_employer_income, previous_employer_tax
        (the last three may be blank = 0, which is listed as a warning so missing data is seen, not guessed).
  live  built from live payslips of the financial year before the cut-over month (see opening_from_live).
Validation lists employee CODES and the problem only, never an amount. Errors block approval; warnings do not.
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.payroll.models_opening_balance import OpeningBalance, OpeningBalanceBatch
from apps.payroll.services_salary_masters import MastersError, audit

COLUMNS = ('employee_code', 'taxable_earnings', 'tds_deducted', 'exemptions', 'previous_employer_income', 'previous_employer_tax')
AMOUNTS = COLUMNS[1:]
ZERO = Decimal('0')


class BalanceError(MastersError):
    """The import or approval cannot go ahead (the reasons are in `problems`)."""


class BalanceSeparationError(BalanceError):
    """The person who prepared a batch tried to approve it."""


def _fy_start_date(fy_start: int) -> date:
    from apps.payroll.services_slip_tax import year_position
    return year_position(date(fy_start, 12, 31)).start_date


def check_cutover(fy_start: int, cutover: date) -> None:
    start = _fy_start_date(fy_start)
    if cutover.day != 1:
        raise BalanceError('The cut-over month must be the first day of a month.')
    if cutover <= start or (cutover.year - start.year) * 12 + cutover.month - start.month > 11:
        raise BalanceError(f'The cut-over month must be after the start of FY {fy_start}-{str(fy_start + 1)[2:]} and inside it.')


def parse_csv(text: str) -> list:
    """Rows as dicts (strings). Unknown columns are ignored; missing required ones are an error."""
    reader = csv.DictReader(io.StringIO(text.lstrip('﻿')))
    headers = [name.strip().lower() for name in (reader.fieldnames or [])]
    missing = [name for name in COLUMNS[:3] if name not in headers]
    if missing:
        raise BalanceError(f'The file is missing the column(s): {", ".join(missing)}. Expected: {", ".join(COLUMNS)}.')
    rows = []
    for raw in reader:
        row = {key.strip().lower(): (value or '').strip() for key, value in raw.items() if key}
        if any(row.values()):
            rows.append(row)
    if not rows:
        raise BalanceError('The file has no rows.')
    if len(rows) > 20000:
        raise BalanceError('The file has more than 20,000 rows.')
    return rows


def _amount(value: str, label: str, code: str, errors: list) -> Decimal:
    if value == '':
        return ZERO
    try:
        amount = Decimal(value.replace(',', ''))
    except InvalidOperation:
        errors.append({'employee_code': code, 'problem': f'{label} is not a number.'})
        return ZERO
    if amount < 0:
        errors.append({'employee_code': code, 'problem': f'{label} cannot be negative.'})
    if amount != amount.quantize(Decimal('0.01')):
        errors.append({'employee_code': code, 'problem': f'{label} has more than two decimals.'})
    return amount


def build_rows(raw_rows: list, cutover: date) -> tuple:
    """(clean rows [{employee, amounts...}], report {errors, warnings}). Employees are matched by employee code."""
    errors, warnings, clean, seen = [], [], [], set()
    people = {u.employee_id: u for u in User.objects.filter(employee_id__in=[r.get('employee_code', '') for r in raw_rows]).exclude(employee_id='')}
    for number, raw in enumerate(raw_rows, start=2):
        code = raw.get('employee_code', '')
        if not code:
            errors.append({'employee_code': f'row {number}', 'problem': 'The employee code is blank.'})
            continue
        if code in seen:
            errors.append({'employee_code': code, 'problem': 'The employee appears more than once.'})
            continue
        seen.add(code)
        employee = people.get(code)
        if employee is None:
            errors.append({'employee_code': code, 'problem': 'No employee has this code.'})
            continue
        values = {name: _amount(raw.get(name, ''), name.replace('_', ' ').capitalize(), code, errors) for name in AMOUNTS}
        if values['tds_deducted'] > values['taxable_earnings'] and values['taxable_earnings'] >= 0:
            errors.append({'employee_code': code, 'problem': 'Tax deducted is more than the taxable earnings.'})
        if values['previous_employer_tax'] > values['previous_employer_income']:
            errors.append({'employee_code': code, 'problem': 'Previous employer tax is more than the previous employer income.'})
        for name in ('exemptions', 'previous_employer_income', 'previous_employer_tax'):
            if raw.get(name, '') == '':
                warnings.append({'employee_code': code, 'problem': f'{name.replace("_", " ").capitalize()} is blank and taken as 0.'})
        if employee.date_of_joining and employee.date_of_joining >= cutover:
            warnings.append({'employee_code': code, 'problem': 'The employee joined on or after the cut-over month, so they normally have no opening balance.'})
        clean.append({'employee': employee, **values})
    listed = {row['employee'].pk for row in clean}
    active = User.objects.filter(is_active=True).exclude(employee_id='').filter(date_of_joining__lt=cutover)
    for employee in active.order_by('employee_id'):
        if employee.pk not in listed:
            warnings.append({'employee_code': employee.employee_id, 'problem': 'Active employee with no opening balance row (taken as nothing earned before the cut-over).'})
    return clean, {'errors': errors, 'warnings': warnings}


@transaction.atomic
def create_batch(user, fy_start: int, cutover: date, source: str, clean: list, report: dict, file_name: str = '') -> OpeningBalanceBatch:
    check_cutover(fy_start, cutover)
    batch = OpeningBalanceBatch.objects.create(financial_year_start=fy_start, cutover_month=cutover, source=source, file_name=file_name[:200],
                                               validation=report, row_count=len(clean), prepared_by=user)
    OpeningBalance.objects.bulk_create([OpeningBalance(batch=batch, **row) for row in clean])
    audit(user, 'opening_balances_prepared', batch, {'source': source, 'rows': len(clean), 'errors': len(report['errors']), 'warnings': len(report['warnings'])})
    return batch


def import_csv(user, fy_start: int, cutover: date, text: str, file_name: str = '') -> OpeningBalanceBatch:
    check_cutover(fy_start, cutover)
    clean, report = build_rows(parse_csv(text), cutover)
    return create_batch(user, fy_start, cutover, OpeningBalanceBatch.SOURCE_CSV, clean, report, file_name)


@transaction.atomic
def approve_batch(batch_id, user) -> OpeningBalanceBatch:
    """Maker-checker: not the preparer, no validation errors, and no other approved batch for the year."""
    batch = OpeningBalanceBatch.objects.select_for_update().get(pk=batch_id)
    if user.pk == batch.prepared_by_id:
        raise BalanceSeparationError('You prepared these opening balances, so someone else must approve them.')
    if batch.status != OpeningBalanceBatch.STATUS_DRAFT:
        raise BalanceError(f'Only a draft batch can be approved. This one is {batch.get_status_display().lower()}.')
    if batch.validation.get('errors'):
        raise BalanceError(f'{len(batch.validation["errors"])} problem(s) in the validation report must be fixed first: cancel this batch and import a corrected one.')
    if OpeningBalanceBatch.objects.filter(financial_year_start=batch.financial_year_start, status=OpeningBalanceBatch.STATUS_APPROVED).exists():
        raise BalanceError('Another batch is already approved for this financial year. Cancel it first.')
    batch.status, batch.approved_by, batch.approved_at = OpeningBalanceBatch.STATUS_APPROVED, user, timezone.now()
    try:
        batch.save(update_fields=['status', 'approved_by', 'approved_at', 'updated_at'])
    except IntegrityError as exc:
        raise BalanceError('Another batch is already approved for this financial year.') from exc
    audit(user, 'opening_balances_approved', batch, {'rows': batch.row_count})
    return batch


@transaction.atomic
def cancel_batch(batch_id, user, reason: str) -> OpeningBalanceBatch:
    reason = (reason or '').strip()
    if not reason:
        raise BalanceError('Give a reason for cancelling.')
    batch = OpeningBalanceBatch.objects.select_for_update().get(pk=batch_id)
    if batch.status == OpeningBalanceBatch.STATUS_CANCELLED:
        raise BalanceError('This batch is already cancelled.')
    if batch.status == OpeningBalanceBatch.STATUS_APPROVED and user.pk == batch.prepared_by_id:
        raise BalanceSeparationError('You prepared these opening balances, so someone else must cancel them once approved.')
    batch.status, batch.cancelled_by, batch.cancelled_at, batch.cancel_reason = OpeningBalanceBatch.STATUS_CANCELLED, user, timezone.now(), reason[:300]
    batch.save(update_fields=['status', 'cancelled_by', 'cancelled_at', 'cancel_reason', 'updated_at'])
    audit(user, 'opening_balances_cancelled', batch, {'reason': batch.cancel_reason})
    return batch


def opening_for(employee, fy_start: int):
    """(row, batch) of the approved opening balance for this employee and year, or (None, None)."""
    batch = OpeningBalanceBatch.objects.filter(financial_year_start=fy_start, status=OpeningBalanceBatch.STATUS_APPROVED).first()
    if batch is None:
        return None, None
    return batch.rows.filter(employee=employee).first(), batch
