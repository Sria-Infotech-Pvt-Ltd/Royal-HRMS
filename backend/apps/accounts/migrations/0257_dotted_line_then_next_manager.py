"""Moves leave, work from home, weekly timesheets and attendance corrections to the approval order of the organisation chart: the
dotted-line manager (or the reporting manager, when there is none) first, then the next manager above. A rule somebody changed by hand
is left as it is."""
from django.db import migrations

SHIPPED = {
    'leave': ('hr', 'department_head'), 'wfh': ('reporting_manager', 'hr'), 'timesheet': ('reporting_manager', 'hr'),
    'attendance_correction': ('reporting_manager', 'hr'),
}
WANTED = ('reporting_manager', 'next_manager')


def _change(apps, workflow_type: str, current: tuple, wanted: tuple) -> None:
    from core.cache_service import ApprovalWorkflowCacheService

    Rule = apps.get_model('accounts', 'ApprovalWorkflowRule')
    Rule.objects.filter(
        workflow_type=workflow_type, l1_approver_kind=current[0], l2_approver_kind=current[1], updated_by__isnull=True,
    ).update(l1_approver_kind=wanted[0], l2_approver_kind=wanted[1])
    ApprovalWorkflowCacheService.invalidate(workflow_type)


def use_the_organisation_chart(apps, schema_editor):
    for workflow_type, shipped in SHIPPED.items():
        _change(apps, workflow_type, shipped, WANTED)


def use_the_earlier_rules(apps, schema_editor):
    for workflow_type, shipped in SHIPPED.items():
        _change(apps, workflow_type, WANTED, shipped)


class Migration(migrations.Migration):
    dependencies = [('accounts', '0256_position_access_document_reading_skills')]
    operations = [migrations.RunPython(use_the_organisation_chart, use_the_earlier_rules)]
