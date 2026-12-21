"""
Configure the Permanent employee ID series as the payroll's 90-series: prefix 90 plus a 5-digit sequence, 7 digits in all
(9000001-9099999). Only the Permanent row changes; every other employment type keeps its range and next number.

No employee is renumbered here: HR corrects existing IDs one by one to the November 2026 payroll sheet (Employee Details,
Employment & Assignment, Employee Number). The sheet's highest Permanent ID is 9000071, so the next number is 9000072, or
the number after the highest 90-series ID already held or reserved if that is higher. Starting there, not at 9000001,
means a hire made before every correction is entered cannot take a number that belongs to someone on the sheet.
"""
from django.db import migrations

PERMANENT = 'Permanent'
RANGE_START, RANGE_END = 9000000, 9099999           # exclusive start, inclusive end: issues 9000001-9099999
FIRST_NEW_NUMBER = 9000072                          # highest Permanent ID on the November 2026 payroll sheet is 9000071
OLD_RANGE_START, OLD_RANGE_END = 10000000, 19999999  # the 8-digit Permanent range this replaces (restored on reverse)


def _highest(values, low: int, high: int):
    numbers = [int(v) for v in values if v.isdigit() and not v.startswith('0') and low < int(v) <= high]
    return max(numbers, default=None)


def _highest_claimed(apps, low: int, high: int):
    User = apps.get_model('accounts', 'User')
    HireAction = apps.get_model('accounts', 'HireAction')
    held = User.objects.filter(employee_id__regex=r'^[0-9]+$').values_list('employee_id', flat=True)
    reserved = HireAction.objects.filter(status='draft', reserved_employee_id__regex=r'^[0-9]+$').values_list(
        'reserved_employee_id', flat=True,
    )
    return max((n for n in (_highest(held, low, high), _highest(reserved, low, high)) if n is not None), default=None)


def configure_forward(apps, schema_editor):
    EmployeeCodeSeries = apps.get_model('accounts', 'EmployeeCodeSeries')
    clash = (
        EmployeeCodeSeries.objects.exclude(employment_type=PERMANENT)
        .filter(range_start__lt=RANGE_END, range_end__gt=RANGE_START).first()
    )
    if clash is not None:
        raise RuntimeError(
            f'Cannot move Permanent to the 90-series ({RANGE_START + 1}-{RANGE_END}): it overlaps the '
            f'{clash.employment_type} range ({clash.range_start}-{clash.range_end}). Move that range first.',
        )

    highest = _highest_claimed(apps, RANGE_START, RANGE_END)
    next_number = max(FIRST_NEW_NUMBER, highest + 1 if highest is not None else FIRST_NEW_NUMBER)
    series, created = EmployeeCodeSeries.objects.get_or_create(
        employment_type=PERMANENT,
        defaults={'range_start': RANGE_START, 'range_end': RANGE_END, 'next_sequence': next_number},
    )
    if created:
        return
    if series.range_start == RANGE_START and series.range_end == RANGE_END:
        next_number = max(next_number, series.next_sequence)   # already on the 90-series: never move the counter back
    series.range_start, series.range_end, series.next_sequence = RANGE_START, RANGE_END, next_number
    series.save(update_fields=['range_start', 'range_end', 'next_sequence', 'updated_at'])


def configure_reverse(apps, schema_editor):
    EmployeeCodeSeries = apps.get_model('accounts', 'EmployeeCodeSeries')
    highest = _highest_claimed(apps, OLD_RANGE_START, OLD_RANGE_END)
    EmployeeCodeSeries.objects.filter(employment_type=PERMANENT).update(
        range_start=OLD_RANGE_START, range_end=OLD_RANGE_END,
        next_sequence=(highest + 1) if highest is not None else OLD_RANGE_START + 1,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0235_remove_password_reset_by_admin_template'),
    ]

    operations = [
        migrations.RunPython(configure_forward, configure_reverse),
    ]
