"""Marks salary records that were already replaced, so reading the history by date gives every employee the pay they have now.

Until now payroll read only the active record, and saving over the same (or an earlier) date switched the old one off. Such a
record must not come back into force. Nothing else about any record changes."""
from collections import defaultdict

from django.db import migrations, models


def _replaced(records):
    """Ids of the replaced records of one employee; `records` in the order they were created."""
    active = [record for record in records if record.is_active]
    replaced = set()
    for index, record in enumerate(records):
        later = records[index + 1:]
        same_day_later = any(other.effective_from == record.effective_from for other in later)
        if record.is_active:
            if same_day_later:
                replaced.add(record.pk)
            continue
        saved_over = any(other.effective_from <= record.effective_from for other in later)
        # Switched off although nothing took over from it later: payroll was not paying it.
        after_active = not active or any(other.effective_from <= record.effective_from for other in active)
        if saved_over or after_active:
            replaced.add(record.pk)
    return replaced


def mark_replaced(apps, schema_editor):
    configs = apps.get_model('payroll', 'EmployeeSalaryConfig')
    by_employee = defaultdict(list)
    for record in configs.objects.order_by('created_at', 'id').only('pk', 'employee_id', 'effective_from', 'is_active'):
        by_employee[record.employee_id].append(record)
    replaced = set()
    for records in by_employee.values():
        replaced |= _replaced(records)
    configs.objects.filter(pk__in=replaced).update(is_superseded=True)


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0056_salary_history'),
    ]

    operations = [
        migrations.RunPython(mark_replaced, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="employeesalaryconfig",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_superseded", False)),
                fields=("employee", "effective_from"),
                name="uniq_salary_start_per_employee",
            ),
        ),
    ]
