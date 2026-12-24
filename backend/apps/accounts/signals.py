import logging
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(post_save, sender='accounts.ApprovalWorkflowRule')
@receiver(post_delete, sender='accounts.ApprovalWorkflowRule')
def on_approval_workflow_rule_change(sender, instance, **kwargs):
    from core.cache_service import ApprovalWorkflowCacheService
    ApprovalWorkflowCacheService.invalidate(instance.workflow_type)


@receiver(post_save, sender='accounts.Company')
def on_company_change(sender, instance, **kwargs):
    from core.cache_service import CompanyCacheService, FinancialYearCacheService
    FinancialYearCacheService.invalidate()
    CompanyCacheService.invalidate()


# ─── Phase 2 Task J: write-through mirror onto the new form engine ─────────
# The old onboarding config endpoints stay the source of truth while
# feature flag forms.v2 is OFF; every save here also syncs the mirrored
# FieldDefinition/FormLayout rows, so turning the flag on later loses
# nothing. See services_onboarding_sync.py for what is/isn't mirrored.

@receiver(post_save, sender='accounts.OnboardingFieldConfig')
def on_onboarding_field_config_change(sender, instance, **kwargs):
    from apps.platform_core import services_onboarding_sync
    try:
        services_onboarding_sync.sync_field_config(instance)
    except Exception:
        logger.warning('forms.v2 mirror sync failed for OnboardingFieldConfig %s', instance.field_key, exc_info=True)


@receiver(post_save, sender='accounts.OnboardingSection')
def on_onboarding_section_change(sender, instance, **kwargs):
    from apps.platform_core import services_onboarding_sync
    try:
        services_onboarding_sync.sync_section(instance)
    except Exception:
        logger.warning('forms.v2 mirror sync failed for OnboardingSection %s', instance.pk, exc_info=True)


# ─── Phase 4 Task K.1: bump the new authz effective-permissions cache whenever what a position (or
# everyone) may do changes. PositionAssignment/FieldPermission changes bump it from apps/platform_core/signals.py.

@receiver(post_save, sender='accounts.PositionPermission')
@receiver(post_delete, sender='accounts.PositionPermission')
@receiver(post_save, sender='accounts.BaselinePermission')
@receiver(post_delete, sender='accounts.BaselinePermission')
@receiver(post_save, sender='accounts.EmployeePermission')
@receiver(post_delete, sender='accounts.EmployeePermission')
def on_access_permission_change(sender, instance, **kwargs):
    from apps.platform_core import cache as metadata_cache
    metadata_cache.bump_version('authz')


# Employees created by the hire wizard, bulk import or candidate conversion carry the branch NAME text; the real
# link (branch_fk) is what the Company Codes employee counts read. Fill the link whenever it is missing. It never
# overrides a link that is already set.
@receiver(post_save, sender='accounts.User')
def link_user_to_branch(sender, instance, update_fields=None, **kwargs):
    if update_fields is not None and not {'branch', 'branch_fk'} & set(update_fields):
        return
    name = (instance.branch or '').strip()
    if not name or instance.branch_fk_id is not None:
        return
    from apps.branch.models import Branch

    branch = Branch.objects.filter(branch_name__iexact=name).first()
    if branch is None:
        return
    type(instance).objects.filter(pk=instance.pk).update(branch_fk=branch)
    instance.branch_fk = branch


# --- Reporting manager follows the org chart ---------------------------------------------------------------------------------
# A placement, a position (chief flag or unit) or an org unit (parent) changing can change who an employee's immediate head is.
# The stored manager is brought in line after the change commits, and a failure here must never break the org-chart edit itself.

def _run_manager_sync(employee_id=None, unit_id=None):
    from apps.accounts import services_org_chart_managers as sync
    from apps.accounts.models import User
    try:
        if unit_id is not None:
            sync.resync_units([unit_id])
        if employee_id is not None:
            sync.sync_employees(User.objects.filter(pk=employee_id))
    except Exception:
        logger.exception('Reporting manager sync after an org chart change failed (employee=%s unit=%s)', employee_id, unit_id)


def _schedule_manager_sync(employee_id=None, unit_id=None):
    from django.db import transaction
    transaction.on_commit(lambda: _run_manager_sync(employee_id, unit_id))


@receiver(post_save, sender='accounts.Placement')
@receiver(post_delete, sender='accounts.Placement')
def on_placement_change_sync_manager(sender, instance, **kwargs):
    try:
        position = instance.position
        unit_id = position.org_unit_id if position.is_chief else None   # a new or ended chief changes everyone below
    except Exception:  # the position itself is being deleted
        unit_id = None
    _schedule_manager_sync(employee_id=instance.employee_id, unit_id=unit_id)


@receiver(post_save, sender='accounts.Position')
def on_position_change_sync_manager(sender, instance, **kwargs):
    _schedule_manager_sync(unit_id=instance.org_unit_id)


@receiver(post_save, sender='accounts.OrgUnit')
def on_org_unit_change_sync_manager(sender, instance, **kwargs):
    _schedule_manager_sync(unit_id=instance.pk)


# --- A deactivated account is signed out everywhere ------------------------------------------------------------------------------
# Deactivation (exit, HR action, admin) must end every open session at once, not leave refresh tokens usable until they expire.
# Done on the model so every path that saves is_active=False is covered. Blacklisting is idempotent, so saving an account that is
# already inactive costs one query and changes nothing.
@receiver(post_save, sender='accounts.User')
def sign_out_deactivated_user(sender, instance, created=False, update_fields=None, **kwargs):
    if created or instance.is_active:
        return
    if update_fields is not None and 'is_active' not in update_fields:
        return
    from django.db import transaction

    def _revoke():
        from apps.accounts.services_sessions import end_sessions_now
        try:
            revoked = end_sessions_now([instance.pk])
        except Exception:
            logger.exception('Could not sign out deactivated user %s', instance.pk)
            return
        if revoked:
            from apps.accounts.models import AuditLog
            AuditLog.objects.create(user=instance, action='sessions_revoked', module='accounts',
                                    changes={'reason': 'account deactivated', 'sessions_ended': revoked})
            logger.info('Signed out deactivated user %s (%s sessions)', instance.pk, revoked)

    transaction.on_commit(_revoke)


@receiver(post_save, sender='accounts.Position')
def give_new_seat_its_starter_permissions(sender, instance, created, raw=False, **kwargs):
    """A new HR seat or team-manager seat starts with its default permissions instead of nothing (see
    services_default_seat_permissions). Only on creation: later edits by an administrator are never undone."""
    if not created or raw:
        return
    from apps.accounts.services_default_seat_permissions import apply_default_permissions
    try:
        apply_default_permissions(instance)
    except Exception:  # noqa: BLE001 - creating a seat must not fail because its starter permissions could not be written
        logger.warning('Default permissions could not be set for seat %s', instance.pk, exc_info=True)
