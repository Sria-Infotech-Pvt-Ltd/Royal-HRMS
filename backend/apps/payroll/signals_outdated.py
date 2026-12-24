"""Calculated-but-unreleased payslips become outdated when their inputs change (services_payroll_outdated).

Signals rather than calls in each view, so every way of changing these records (the settings screens, the Django admin,
imports) is covered."""
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from apps.payroll.models import (
    BranchPayrollConfig, EmployeePFSettings, EmployeeSalaryConfig, EpsWageCeilingRevision, PayrollSettings, SalaryComponent,
    SalaryComponentRevision, StatutoryConfig,
)
from apps.payroll.services_payroll_outdated import (
    mark_all_payslips_outdated, mark_branch_payslips_outdated, mark_employee_payslips_outdated,
    mark_salary_period_outdated, mark_structure_payslips_outdated,
)

_PAY_SETTINGS_FIELDS = (
    'eps_rate', 'edli_rate', 'epf_admin_rate', 'gratuity_rate', 'default_working_days_per_month',
)


@receiver(post_delete, sender=EmployeeSalaryConfig)
def _salary_config_deleted(sender, instance, **kwargs):
    if not instance.is_superseded:   # a replaced record never paid anything
        mark_salary_period_outdated(instance, 'The employee\'s CTC record was deleted.')


@receiver(post_save, sender=EmployeeSalaryConfig)
def _salary_config_changed(sender, instance, created=False, **kwargs):
    if created:
        # A new record only changes the periods it is in force in; an edit may have moved its dates.
        mark_salary_period_outdated(instance, 'The employee\'s CTC record changed.')
        return
    mark_employee_payslips_outdated([instance.employee_id], 'The employee\'s CTC record changed.')


@receiver([post_save, post_delete], sender=EmployeePFSettings)
def _pf_settings_changed(sender, instance, **kwargs):
    mark_employee_payslips_outdated([instance.employee_id], 'The employee\'s PF settings changed.')


@receiver([post_save, post_delete], sender=SalaryComponent)
def _component_changed(sender, instance, **kwargs):
    mark_structure_payslips_outdated(instance.structure_id, f'Salary structure component "{instance.name}" changed.')


@receiver([post_save, post_delete], sender=SalaryComponentRevision)
def _component_revision_changed(sender, instance, **kwargs):
    component = SalaryComponent.objects.filter(pk=instance.component_id).only('structure_id', 'name').first()
    if component is not None:
        mark_structure_payslips_outdated(
            component.structure_id, f'Salary structure component "{component.name}" changed.',
        )


@receiver([post_save, post_delete], sender=BranchPayrollConfig)
def _company_code_config_changed(sender, instance, **kwargs):
    from apps.branch.models import Branch

    branch_name = Branch.objects.filter(pk=instance.branch_id).values_list('branch_name', flat=True).first()
    if branch_name:
        mark_branch_payslips_outdated(branch_name, 'The company code payroll configuration changed.')


@receiver(post_save, sender=StatutoryConfig)
def _statutory_changed(sender, instance, **kwargs):
    from apps.branch.models import Branch

    for branch_name in Branch.objects.filter(state_id=instance.state_id).values_list('branch_name', flat=True):
        mark_branch_payslips_outdated(branch_name, 'The state statutory configuration changed.')


@receiver([post_save, post_delete], sender=EpsWageCeilingRevision)
def _eps_ceiling_changed(sender, instance, **kwargs):
    mark_all_payslips_outdated('The EPS wage ceiling changed.')


@receiver(pre_save, sender=PayrollSettings)
def _remember_pay_settings(sender, instance, **kwargs):
    previous = sender.objects.filter(pk=instance.pk).values(*_PAY_SETTINGS_FIELDS).first() if instance.pk else None
    instance._previous_pay_settings = previous


@receiver(post_save, sender=PayrollSettings)
def _pay_settings_changed(sender, instance, created, **kwargs):
    previous = getattr(instance, '_previous_pay_settings', None)
    if created or previous is None:
        return
    # Compared as the database stores them: an unsaved default is a float (8.33), the stored value a Decimal('8.33').
    def stored(field):
        return sender._meta.get_field(field).to_python(getattr(instance, field))

    if any(previous[field] != stored(field) for field in _PAY_SETTINGS_FIELDS):
        mark_all_payslips_outdated('Company payroll settings (statutory rates) changed.')
