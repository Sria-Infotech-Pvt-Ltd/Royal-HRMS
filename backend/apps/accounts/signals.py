import logging
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(post_save, sender='accounts.Department')
@receiver(post_delete, sender='accounts.Department')
def on_department_change(sender, instance, **kwargs):
    from core.cache_service import DepartmentCacheService
    DepartmentCacheService.invalidate_all()


@receiver(post_save, sender='accounts.Designation')
@receiver(post_delete, sender='accounts.Designation')
def on_designation_change(sender, instance, **kwargs):
    from core.cache_service import DesignationCacheService
    DesignationCacheService.invalidate_all()


@receiver(post_save, sender='accounts.ApprovalWorkflowRule')
@receiver(post_delete, sender='accounts.ApprovalWorkflowRule')
def on_approval_workflow_rule_change(sender, instance, **kwargs):
    from core.cache_service import ApprovalWorkflowCacheService
    ApprovalWorkflowCacheService.invalidate(instance.workflow_type, instance.branch_id)


@receiver(post_save, sender='accounts.Company')
def on_company_change(sender, instance, **kwargs):
    from core.cache_service import CompanyCacheService, FinancialYearCacheService
    FinancialYearCacheService.invalidate()
    CompanyCacheService.invalidate()


@receiver(post_save, sender='accounts.EmployeeProfile')
def on_employee_profile_saved(sender, instance, raw=False, **kwargs):
    """Keep the first EmployeeExperience record in step when the single
    previous-employer fields are written through an older path (profile
    serializers, mobile app). Writes made by the experience API itself use
    queryset.update(), so they never come back through here."""
    if raw:
        return
    from apps.accounts.experience import sync_first_record_from_profile
    try:
        sync_first_record_from_profile(instance)
    except Exception:
        logger.exception('Experience sync failed for profile %s', instance.pk)
