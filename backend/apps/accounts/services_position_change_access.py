"""
Who may do what in the position change workflow. Decided here, on the server, for every request; screens only mirror it.

  raise    the employee's own reporting manager (or, when they have none, their reporting approver). An administrator may raise it
           for somebody with no reporting manager only while the company has switched that exception on, and has to say why.
  direct   a superuser, or somebody an administrator gave this right (services_position_editors), changes a position but never their
           own. Nobody approves it: it is stored as a request they raised and decided themselves, so the history, the seat checks and
           the dates work as always, and audited as a direct change.
  decide   people holding BOTH employees.approve and employees.edit (HR). Which of them: whoever HR Admin named for the branch in
           Position Change settings; with nobody named, the HR people of the employee's own branch.
           Nobody ever decides a request they raised, or one about themselves.
  see      your own requests; HR the submitted requests of the branches they cover; HR Admin (settings.edit) every submitted one.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Q, QuerySet

from apps.accounts.models import PositionChangeApprover, PositionChangeRequest, PositionChangeSettings, User
from apps.accounts.services_position_editors import may_change_directly
from apps.accounts.services_reporting_line import resolve_manager_with_source
from core.access import shares_branch, users_with_permission
from core.permissions import has_perm

APPROVER_PERMISSIONS = ('employees.approve', 'employees.edit')
ADMIN_PERMISSION = 'settings.edit'


def workflow_settings() -> PositionChangeSettings:
    return PositionChangeSettings.objects.get_or_create(is_singleton=True)[0]


def holds_approver_permissions(user: User) -> bool:
    return bool(user.is_available and all(has_perm(user, codename) for codename in APPROVER_PERMISSIONS))


def is_workflow_admin(user: User) -> bool:
    return has_perm(user, ADMIN_PERMISSION)


# ── Raising ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RaiseAccess:
    is_allowed: bool
    is_admin_override: bool = False
    is_direct: bool = False   # takes effect without an approval (services_position_editors)
    refusal: str = ''


def responsible_manager(employee: User, *, placements: list | None = None, page_cache: dict | None = None) -> User | None:
    """The person who raises changes for `employee`: the reporting manager, or the reporting approver of someone without one."""
    manager = resolve_manager_with_source(employee, placements=placements, page_cache=page_cache).user
    if manager is not None:
        return manager
    approver = employee.reporting_approver
    return approver if approver is not None and approver.is_available and approver.pk != employee.pk else None


def _may_admin_raise(actor: User, page_cache: dict) -> bool:
    """HR Admin, while the company has the exception switched on. The same for everybody `actor` looks at, so a list asks once."""
    if 'may_admin_raise' not in page_cache:
        page_cache['may_admin_raise'] = is_workflow_admin(actor) and workflow_settings().can_admin_raise
    return page_cache['may_admin_raise']


def raise_access(actor: User, employee: User, *, placements: list | None = None, page_cache: dict | None = None) -> RaiseAccess:
    """`placements` and `page_cache` (one dict per actor and list) are what a list already loaded; see resolve_manager_with_source."""
    if actor.pk == employee.pk:
        return RaiseAccess(False, refusal='You cannot request a change of your own position.')
    if not employee.is_active:
        return RaiseAccess(False, refusal='This employee is no longer active.')
    if may_change_directly(actor, employee, page_cache):
        return RaiseAccess(True, is_direct=True)
    manager = responsible_manager(employee, placements=placements, page_cache=page_cache)
    if manager is not None:
        if manager.pk == actor.pk:
            return RaiseAccess(True)
        return RaiseAccess(False, refusal='Only the employee\'s reporting manager can request a position change.')
    if _may_admin_raise(actor, {} if page_cache is None else page_cache):
        return RaiseAccess(True, is_admin_override=True)
    return RaiseAccess(False, refusal='This employee has no manager yet. Place a head above them in the organisation chart, or choose a dotted-line manager.')


# ── Deciding ───────────────────────────────────────────────────────────────────

def _covers(row: PositionChangeApprover, employee: User) -> bool:
    if row.branch_id is None:
        return True
    if employee.branch_fk_id:
        return row.branch_id == employee.branch_fk_id
    return bool(employee.branch) and row.branch.branch_name == employee.branch


def _named_approvers(employee: User) -> list[User]:
    rows = PositionChangeApprover.objects.filter(user__is_active=True, user__login_disabled=False).select_related('user', 'branch')
    return [row.user for row in rows if _covers(row, employee)]


def _is_party(user: User, change: PositionChangeRequest) -> bool:
    return user.pk in (change.requested_by_id, change.employee_id)


def _usable_named_approvers(change: PositionChangeRequest) -> list[User]:
    """Named approvers who can really decide THIS request. The raiser, the employee and people who lost the permissions do not
    count: if only they are left, the branch's HR decides instead of the request waiting for nobody."""
    return [user for user in _named_approvers(change.employee) if not _is_party(user, change) and holds_approver_permissions(user)]


def decide_refusal(user: User, change: PositionChangeRequest) -> str | None:
    """Why `user` may not approve or reject `change`, or None. The status of the request is checked separately."""
    if user.pk == change.requested_by_id:
        return 'You raised this request, so somebody else has to decide it.'
    if user.pk == change.employee_id:
        return 'You cannot decide a request about your own position.'
    if not holds_approver_permissions(user):
        return 'You do not have permission to decide position changes.'
    named = _usable_named_approvers(change)
    if named:
        return None if any(person.pk == user.pk for person in named) else 'Another HR approver is assigned to this branch.'
    if user.is_superuser or is_workflow_admin(user) or shares_branch(user, change.employee):
        return None
    return 'This employee belongs to another branch.'


def cancel_scheduled_refusal(user: User, change: PositionChangeRequest) -> str | None:
    """Why `user` may not call off an approved change before its date: as for deciding it, except that somebody may take back
    a change they made directly."""
    is_own_direct_change = change.requested_by_id == change.decided_by_id == user.pk
    return None if is_own_direct_change and may_change_directly(user, change.employee) else decide_refusal(user, change)


def approvers_for(change: PositionChangeRequest) -> list[User]:
    """The people to tell that `change` waits for a decision: the named approvers, else the branch's HR, else HR Admin. Empty when
    nobody at all can decide it; unblockers_for() then says who has to put that right."""
    named = _usable_named_approvers(change)
    if named:
        return named
    holds_everything = Q()
    for codename in APPROVER_PERMISSIONS:
        holds_everything &= users_with_permission(codename)
    people = list(_reachable_people(change).filter(holds_everything | Q(is_superuser=True)).distinct())
    in_branch = [person for person in people if shares_branch(person, change.employee)]
    return in_branch or [person for person in people if person.is_superuser or is_workflow_admin(person)]


def unblockers_for(change: PositionChangeRequest) -> list[User]:
    """HR Admin: whoever can name an approver when a request has none."""
    return list(_reachable_people(change).filter(users_with_permission(ADMIN_PERMISSION) | Q(is_superuser=True)).distinct())


def _reachable_people(change: PositionChangeRequest) -> QuerySet:
    """Everybody who can sign in, except the two people the request is about."""
    return User.objects.filter(is_active=True, login_disabled=False).exclude(pk__in=[change.requested_by_id, change.employee_id])


# ── Seeing ─────────────────────────────────────────────────────────────────────

def _branch_condition(user: User) -> Q | None:
    """Which employees' requests an HR approver sees; None means every branch."""
    rows = list(PositionChangeApprover.objects.filter(user=user).select_related('branch'))
    if any(row.branch_id is None for row in rows):
        return None
    condition = Q(pk__in=[])
    if user.branch_fk_id:
        condition |= Q(employee__branch_fk_id=user.branch_fk_id)
    if (user.branch or '').strip():
        condition |= Q(employee__branch_fk__isnull=True, employee__branch=user.branch)
    for row in rows:
        condition |= Q(employee__branch_fk_id=row.branch_id) | Q(employee__branch_fk__isnull=True, employee__branch=row.branch.branch_name)
    return condition


def reviewable_requests(user: User) -> QuerySet:
    """Submitted requests `user` may look at as HR or HR Admin. Never the ones about themselves."""
    submitted = PositionChangeRequest.objects.exclude(status=PositionChangeRequest.STATUS_DRAFT).exclude(employee=user)
    if is_workflow_admin(user):
        return submitted
    if not holds_approver_permissions(user):
        return submitted.none()
    condition = _branch_condition(user)
    return submitted if condition is None else submitted.filter(condition)


def visible_requests(user: User) -> QuerySet:
    """Everything `user` may open: what they raised (drafts included) plus what they may review."""
    return PositionChangeRequest.objects.filter(Q(requested_by=user) | Q(pk__in=reviewable_requests(user).values('pk')))


def can_review(user: User) -> bool:
    return is_workflow_admin(user) or holds_approver_permissions(user)


def can_see_all_outcomes(user: User, employee: User) -> bool:
    """Rejected and cancelled proposals are shown to the people who run the workflow, not to the employee or other viewers."""
    if user.pk == employee.pk:
        return False
    if is_workflow_admin(user):
        return True
    manager = responsible_manager(employee)
    if manager is not None and manager.pk == user.pk:
        return True
    return holds_approver_permissions(user) and shares_branch(user, employee)
