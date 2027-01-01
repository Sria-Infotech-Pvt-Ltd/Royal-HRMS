"""
Who is this employee's manager? One answer, used by every screen and workflow (directory, profile, drawer, edit form, approval
matrix, separation, leave, attendance corrections, feedback), so they can never disagree again (UAT-012).

Order, documented and fixed:
  1. the reporting manager from the organisation chart: the head of the employee's unit, or of the nearest unit above with one;
  2. while the chart has no head above the employee: their dotted-line manager, who then acts as the manager (`is_acting`);
  3. otherwise nobody: every screen then says "Not assigned". There is no silent default such as "CEO Office".

The rules themselves (who is a reporting manager, a dotted-line manager, L1, L2) are in services_manager_line.
"""
from __future__ import annotations

from dataclasses import dataclass

from apps.accounts.models import User

SOURCE_ORG_CHART = 'org_chart'
SOURCE_DOTTED_LINE = 'dotted_line'   # nobody above in the chart yet, so the dotted-line manager acts
SOURCE_NONE = 'none'


@dataclass(frozen=True)
class ManagerResolution:
    user: User | None
    source: str  # SOURCE_ORG_CHART / SOURCE_DOTTED_LINE / SOURCE_NONE

    @property
    def is_acting(self) -> bool:
        return self.source == SOURCE_DOTTED_LINE

    @property
    def reporting_manager(self) -> User | None:
        """The manager the organisation chart gives, or None: what a "Reporting manager" field shows."""
        return self.user if self.source == SOURCE_ORG_CHART else None


def _usable(candidate: User | None, employee: User) -> bool:
    return candidate is not None and candidate.is_available and candidate.pk != employee.pk


def _chain_from_placement(placement, page_cache: dict) -> list:
    """The org-unit chain (own unit first, root last) of an already-loaded placement, using one parent map per page."""
    from django.utils import timezone

    from apps.accounts.models import OrgUnit

    if placement.effective_from > timezone.localdate():
        return []  # not in force yet, so the employee holds no seat today
    parents = page_cache.get('parents')
    if parents is None:
        parents = page_cache['parents'] = dict(OrgUnit.objects.values_list('id', 'parent_id'))
    chain, seen, unit_id = [], set(), placement.position.org_unit_id
    while unit_id is not None and unit_id not in seen:
        chain.append(unit_id)
        seen.add(unit_id)
        unit_id = parents.get(unit_id)
    return chain


def resolve_manager_with_source(employee: User, *, placements: list | None = None, page_cache: dict | None = None) -> ManagerResolution:
    """`placements` (the employee's placements in force today, possibly empty) and `page_cache` are optional: the employee
    directory passes what it already loaded and a dict shared by the whole page, so resolving the org-chart manager costs one
    query per org unit instead of several per employee. Without them the original per-employee queries run."""
    stored = getattr(employee, 'reporting_manager', None)
    if employee.reporting_manager_from_org_chart and _usable(stored, employee):
        return ManagerResolution(stored, SOURCE_ORG_CHART)

    from apps.accounts.services_approval import resolve_employee_org_unit_chief
    from apps.accounts.services_manager_line import dotted_line_manager
    if placements is not None and page_cache is not None:
        chain = _chain_from_placement(placements[0], page_cache) if placements else []
        chief = resolve_employee_org_unit_chief(employee, chain=chain, chief_cache=page_cache.setdefault('chiefs', {}))
    else:
        chief = resolve_employee_org_unit_chief(employee)
    if _usable(chief, employee):
        return ManagerResolution(chief, SOURCE_ORG_CHART)
    acting = dotted_line_manager(employee)
    return ManagerResolution(acting, SOURCE_DOTTED_LINE) if acting is not None else ManagerResolution(None, SOURCE_NONE)


def resolve_manager(employee: User) -> User | None:
    return resolve_manager_with_source(employee).user


# ─── Approver route: who actually decides when the manager cannot ──────────────────────────────────────────────────────────

APPROVER_SOURCES = ('reporting_manager', 'reporting_approver', 'branch_hr', 'company_admin')
SOURCE_LABELS = {
    'reporting_manager': 'reporting manager',
    'reporting_approver': 'reporting approver',
    'branch_hr': 'branch HR',
    'company_admin': 'company HR/admin',
}


def approver_fallback_order() -> tuple:
    """The configured order (settings.APPROVER_FALLBACK_ORDER, env APPROVER_FALLBACK_ORDER); unknown names are ignored."""
    from django.conf import settings

    configured = getattr(settings, 'APPROVER_FALLBACK_ORDER', None) or APPROVER_SOURCES
    order = tuple(name for name in configured if name in APPROVER_SOURCES)
    return order or APPROVER_SOURCES


@dataclass(frozen=True)
class ApproverRoute:
    user: User | None
    source: str                 # one of APPROVER_SOURCES, or '' when nobody could be found
    skipped: tuple = ()         # sources tried first that had nobody, in order

    def skipped_note(self) -> str:
        """'Manager stage skipped - no manager assigned' style text, or '' when nothing was skipped."""
        if not self.skipped:
            return ''
        names = ', '.join(SOURCE_LABELS[name] for name in self.skipped)
        target = SOURCE_LABELS.get(self.source, 'nobody')
        return f'No {names} could be found, so this was routed to the {target}.' if self.user else f'No {names} could be found and nobody else could approve.'


def _branch_hr(employee: User) -> User | None:
    from core.access import users_with_permission
    from apps.branch.models import Branch

    if _usable(getattr(employee, 'hr', None), employee):
        return employee.hr
    branch_name = (employee.branch or '').strip()
    if not branch_name:
        return None
    branch = Branch.objects.select_related('hr').filter(branch_name__iexact=branch_name).first()
    if branch and _usable(branch.hr, employee):
        return branch.hr
    return (
        User.objects.filter(users_with_permission('leave.approve'), is_active=True, login_disabled=False, branch__iexact=branch_name)
        .exclude(pk=employee.pk).order_by('date_joined').first()
    )


def _company_admin(employee: User) -> User | None:
    from core.access import users_with_permission

    admins = User.objects.filter(users_with_permission('settings.edit'), is_active=True, login_disabled=False)
    return admins.exclude(pk=employee.pk).order_by('date_joined').first()


def resolve_approver_route(employee: User, exclude_sources: tuple = (), accepts=None) -> ApproverRoute:
    """The first person who can decide for `employee`, trying the configured order and remembering which sources had nobody.

    Default order: reporting manager -> reporting approver -> branch HR -> company HR/admin. `exclude_sources` lets a stage that
    is NOT the manager stage (for example the HR stage) start further down the list. `accepts(person)` turns down a candidate who
    cannot take this stage (already acting at the other stage, no approval permission); the next source is then tried."""
    skipped = []
    for source in approver_fallback_order():
        if source in exclude_sources:
            continue
        if source == 'reporting_manager':
            candidate = resolve_manager(employee)
        elif source == 'reporting_approver':
            candidate = getattr(employee, 'reporting_approver', None)
            candidate = candidate if _usable(candidate, employee) else None
        elif source == 'branch_hr':
            candidate = _branch_hr(employee)
        else:
            candidate = _company_admin(employee)
        if candidate is not None and (accepts is None or accepts(candidate)):
            return ApproverRoute(candidate, source, tuple(skipped))
        skipped.append(source)
    return ApproverRoute(None, '', tuple(skipped))
