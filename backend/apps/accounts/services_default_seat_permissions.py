"""Starter permissions for the two kinds of seat that cannot work without any: HR seats and team-manager seats.

Access follows the seat a person holds (see core.access). A new seat starts with NO permissions, so an HR Operations lead or a
reporting manager got only the self-service baseline: no leave / WFH / expense queue, no approval requests, no HR screens.
These starter sets are what real companies give those seats on day one:
  * Team manager: decide the requests of their direct reports (leave, WFH, expenses, timesheets, attendance corrections), see
    attendance and the people they manage, review their team's performance.
  * HR operations: everything a manager has, plus run the employee lifecycle (onboarding, confirmation, actions, leave records,
    announcements, recruitment), but never payroll, settings, salary / ID data or exports, which stay with an administrator.
Nothing here is a live link: a seat's own permissions can be edited afterwards (Settings > Access) and are never reset.
"""
from __future__ import annotations

import logging
import re

from django.db import transaction

from apps.accounts.models import AuditLog, Permission, Position, PositionPermission
from apps.accounts.models_permission_template import PermissionTemplate
from apps.accounts.services_access_guards import SENSITIVE_PERMISSIONS
from apps.accounts.services_sessions import current_holder_ids, force_relogin

logger = logging.getLogger(__name__)

MANAGER_TEMPLATE = 'Team Manager (default)'
HR_TEMPLATE = 'HR Operations (default)'

MANAGER_PERMISSIONS = frozenset({
    'leave.approve', 'wfh.approve', 'expenses.approve', 'timesheet.approve', 'timesheet.report',
    'attendance.view', 'attendance.create', 'attendance_requirement.view', 'employees.view', 'performance.review_team',
})
HR_PERMISSIONS = MANAGER_PERMISSIONS | frozenset({
    'employees.create', 'employees.edit', 'employees.confirm', 'employees.raise_action', 'employees.approve',
    'onboarding.approve', 'onboarding.edit', 'leave.edit', 'leave.record', 'expenses.edit', 'attendance.edit',
    'attendance_requirement.manage', 'attendance_requirement.waive', 'timesheet.unlock', 'separation.approve',
    'announcements.create', 'announcements.edit', 'announcements.delete', 'announcements.view',
    'documents.create', 'recruitment.view', 'recruitment.create', 'recruitment.edit', 'recruitment.approve',
    'candidate.view', 'candidate.create', 'candidate.edit', 'assessments.view', 'assessments.create', 'assessments.edit',
    'hr_help.respond', 'reports.view', 'org_unit.view', 'position.view', 'performance.manage_cycles',
})
# Money, settings, salary / ID data, exports and oversight powers are never part of a default (SENSITIVE_PERMISSIONS).
MANAGER_PERMISSIONS = MANAGER_PERMISSIONS - SENSITIVE_PERMISSIONS
HR_PERMISSIONS = HR_PERMISSIONS - SENSITIVE_PERMISSIONS
_HR_SEAT = re.compile(r'\bhr\b|human resources|people operations|people (&|and) culture', re.IGNORECASE)


def _is_hr_seat(position: Position) -> bool:
    return bool(_HR_SEAT.search(f'{position.org_unit.name} {position.title}'))


def default_set_for(position: Position) -> tuple[str, frozenset[str], bool] | None:
    """(template name, permissions, can_manage_team) a seat should start with, or None when it needs nothing."""
    if _is_hr_seat(position):
        return HR_TEMPLATE, HR_PERMISSIONS, bool(position.can_manage_team)
    if position.can_manage_team:
        return MANAGER_TEMPLATE, MANAGER_PERMISSIONS, True
    return None


def _ensure_template(name: str, codenames: frozenset[str], manages_team: bool) -> PermissionTemplate:
    """The named bundle, so Settings shows (and can reapply) exactly what the defaults are. Only created, never overwritten."""
    template, created = PermissionTemplate.objects.get_or_create(name=name, defaults={
        'description': 'Starter permissions given automatically to new seats of this kind.', 'can_manage_team': manages_team})
    if created:
        template.permissions.set(Permission.objects.filter(codename__in=codenames))
    return template


def apply_default_permissions(position: Position, actor=None) -> bool:
    """Give a seat that has no permissions yet its starter set. Never touches a seat that already has any. True if it changed."""
    chosen = default_set_for(position)
    if chosen is None or position.position_permissions.exists():
        return False
    name, codenames, manages_team = chosen
    with transaction.atomic():
        permissions = list(Permission.objects.filter(codename__in=codenames))
        PositionPermission.objects.bulk_create(PositionPermission(position=position, permission=p, granted_by=actor) for p in permissions)
        _ensure_template(name, codenames, manages_team)
        AuditLog.objects.create(
            user=actor, action='position_default_permissions', module='org_structure', object_id=str(position.pk),
            changes={'position': position.title, 'set': name, 'permissions': sorted(p.codename for p in permissions)})
    holders = current_holder_ids(position)
    if holders:
        force_relogin(holders)   # so the people already in the seat pick the new access up at their next request
    logger.info('Default permissions (%s) given to seat %s', name, position.pk)
    return True
