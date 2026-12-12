# Payroll no longer depends on attendance (apps.payroll.services_payroll_method).
#
# * New runs are attendance free: payroll_method defaults to without_attendance. Existing rows keep the attendance_based value
#   0050 gave them (how they were calculated), so historical payroll records are unchanged.
# * An unfinished run still waiting for the attendance sign-off (draft / attendance_pending) no longer waits for it: it becomes
#   ready to calculate (attendance_approved), so managers are no longer asked or reminded to sign off. Each release is audited.
#   Nothing else changes: approvals already given stay on record, and such a run has no payslips yet.
# Reversing restores the old default only. Released runs stay ready to calculate; the audit log names each one.

from django.db import migrations, models
from django.utils import timezone

_WAITING = ('draft', 'attendance_pending')
_READY = 'attendance_approved'


def release_runs_waiting_for_attendance(apps, schema_editor):
    PayrollCycle = apps.get_model('payroll', 'PayrollCycle')
    AuditLog = apps.get_model('accounts', 'AuditLog')
    waiting = list(PayrollCycle.objects.filter(status__in=_WAITING).select_related('branch'))
    AuditLog.objects.bulk_create([
        AuditLog(
            user=None, action='payroll_attendance_signoff_released', module='payroll', object_id=str(cycle.pk),
            changes={'from': cycle.status, 'to': _READY, 'reason': 'Payroll no longer requires attendance approval.'},
            branch=cycle.branch.branch_name if cycle.branch_id else '',
        )
        for cycle in waiting
    ])
    PayrollCycle.objects.filter(pk__in=[cycle.pk for cycle in waiting]).update(status=_READY, updated_at=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0098_auditlog_user_created_idx"),
        ("payroll", "0050_payrollcycle_payroll_method"),
    ]

    operations = [
        migrations.AlterField(
            model_name="payrollcycle",
            name="payroll_method",
            field=models.CharField(default="without_attendance", max_length=20),
        ),
        migrations.RunPython(release_runs_waiting_for_attendance, migrations.RunPython.noop),
    ]
