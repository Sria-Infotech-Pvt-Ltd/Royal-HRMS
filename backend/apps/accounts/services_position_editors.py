"""
People an administrator allows to change positions (and with them the org unit) directly, without an approval.

The administrator picks them in Position Changes > Settings, for one branch or for all of them. Only somebody who may edit employees
(employees.edit) can be picked, and the right ends by itself when they lose that permission. Like everybody, they can never change
their own position, and giving a sensitive seat still needs the permissions of that seat (services_access_guards).
"""
from __future__ import annotations

from django.db.models import Q, QuerySet

from apps.accounts.models import PositionDirectEditor, User
from core.access import is_full_access, users_with_permission
from core.optional_tables import has_table
from core.permissions import has_perm

EDITOR_PERMISSION = 'employees.edit'
_CACHE_KEY = 'position_editor_branches'


def _branches_of(actor: User, page_cache: dict) -> list[tuple]:
    """(branch pk, branch name) of each right `actor` was given; (None, '') means every branch. Asked once per list."""
    if _CACHE_KEY not in page_cache:
        rows = []
        if has_table(PositionDirectEditor) and has_perm(actor, EDITOR_PERMISSION):
            rows = list(PositionDirectEditor.objects.filter(user=actor).values_list('branch_id', 'branch__branch_name'))
        page_cache[_CACHE_KEY] = [(branch_id, name or '') for branch_id, name in rows]
    return page_cache[_CACHE_KEY]


def may_change_directly(actor: User, employee: User, page_cache: dict | None = None) -> bool:
    """A superuser, or somebody an administrator gave this right for the employee's branch. Never for one's own position."""
    if actor.pk == employee.pk:
        return False
    if is_full_access(actor):
        return True
    for branch_id, name in _branches_of(actor, {} if page_cache is None else page_cache):
        if branch_id is None or branch_id == employee.branch_fk_id or (employee.branch_fk_id is None and name and name == employee.branch):
            return True
    return False


def directly_changeable(actor: User) -> Q:
    """Q matching the employees may_change_directly() accepts, apart from `actor`."""
    if is_full_access(actor):
        return Q()
    condition = Q(pk__in=[])
    for branch_id, name in _branches_of(actor, {}):
        if branch_id is None:
            return Q()
        condition |= Q(branch_fk_id=branch_id) | Q(branch_fk__isnull=True, branch=name)
    return condition


def eligible_editors(viewer: User) -> QuerySet:
    """Who `viewer` may give this right to: active people who may edit employees, never themselves. A superuser has it already."""
    return (
        User.objects.filter(users_with_permission(EDITOR_PERMISSION), is_active=True, login_disabled=False, is_superuser=False)
        .exclude(pk=viewer.pk).exclude(employee_id='').distinct().order_by('full_name')
    )
