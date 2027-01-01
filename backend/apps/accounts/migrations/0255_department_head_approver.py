"""Adds "Department head" as a kind of approver (choices only, no column changes) and moves the leave rule to HR first, department
head second. A leave rule somebody already changed is left exactly as it is; every other workflow keeps its rule."""
from django.db import migrations, models

KINDS = [('reporting_manager', 'Reporting manager'), ('hr', 'HR partner'), ('department_head', 'Department head'), ('person', 'A specific person')]
BEFORE = {'l1_approver_kind': 'reporting_manager', 'l2_approver_kind': 'hr'}
AFTER = {'l1_approver_kind': 'hr', 'l2_approver_kind': 'department_head'}


def _move_leave_rule(apps, current: dict, wanted: dict) -> None:
    Rule = apps.get_model('accounts', 'ApprovalWorkflowRule')
    Rule.objects.filter(workflow_type='leave', updated_by__isnull=True, **current).update(**wanted)   # never one an administrator saved
    from core.cache_service import ApprovalWorkflowCacheService
    ApprovalWorkflowCacheService.invalidate('leave')


def use_hr_then_department_head(apps, schema_editor):
    _move_leave_rule(apps, BEFORE, AFTER)


def use_manager_then_hr(apps, schema_editor):
    _move_leave_rule(apps, AFTER, BEFORE)


class Migration(migrations.Migration):
    dependencies = [('accounts', '0254_seed_confirmation_letter')]
    operations = [
        migrations.AlterField('approvalworkflowrule', 'l1_approver_kind', models.CharField(blank=True, choices=KINDS, default='', max_length=20)),
        migrations.AlterField('approvalworkflowrule', 'l2_approver_kind', models.CharField(blank=True, choices=KINDS, default='', max_length=20)),
        migrations.RunPython(use_hr_then_department_head, use_manager_then_hr),
    ]
