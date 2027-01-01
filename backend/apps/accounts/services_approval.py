"""
Shared approval-chain resolution for every two-stage (L1/L2) request
workflow — leave, attendance correction, work-from-home, and any future
one. Previously copy-pasted identically into apps/hrms/views/leave.py and
apps/attendance/services_hr_corrections.py; extracted here once a third
consumer (work-from-home) needed the exact same logic.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Q
from django.utils import timezone

if TYPE_CHECKING:
    from apps.accounts.models import ApprovalWorkflowRule, OrgUnit, User


def workflow_rule(workflow_type: str) -> 'ApprovalWorkflowRule':
    """The approval rule of a workflow. One that has no rule of its own follows the organisation chart (new_default_rule)."""
    from core.cache_service import ApprovalWorkflowCacheService

    return ApprovalWorkflowCacheService.get_rule(workflow_type) or new_default_rule(workflow_type)


def new_default_rule(workflow_type: str) -> 'ApprovalWorkflowRule':
    """L1 the dotted-line or reporting manager, L2 the next manager above (services_manager_line). Not saved."""
    from apps.accounts.models import ApprovalWorkflowRule as Rule

    return Rule(workflow_type=workflow_type, l1_approver_kind=Rule.APPROVER_REPORTING_MANAGER, l2_approver_kind=Rule.APPROVER_NEXT_MANAGER)


def follows_org_chart(rule: 'ApprovalWorkflowRule') -> bool:
    """Both levels come from the organisation chart, so nobody is named by hand for a single employee."""
    return (rule.l1_approver_kind, rule.l2_approver_kind) == (rule.APPROVER_REPORTING_MANAGER, rule.APPROVER_NEXT_MANAGER)


def resolve_approver(kind: str, employee: 'User') -> 'User | None':
    """Resolve an approver kind ('reporting_manager' | 'hr' | 'department_head' | '') to the actual User for an employee."""
    if kind == 'reporting_manager':
        from apps.accounts.services_reporting_line import resolve_manager
        return resolve_manager(employee)
    if kind == 'hr':
        hr = getattr(employee, 'hr', None)
        # An inactive HR partner is the same as no HR partner: the HR stage then falls back (see resolve_approval_chain)
        # instead of waiting on someone who can no longer act.
        return hr if hr is not None and hr.is_available and hr.pk != employee.pk else None
    if kind == 'department_head':
        from apps.accounts.services_department_head import department_head
        return department_head(employee).user
    return None


def _usable_override(approver: 'User | None', employee: 'User') -> 'User | None':
    return approver if approver is not None and approver.is_available and approver.pk != employee.pk else None


def _named_person(rule, level: str) -> 'User | None':
    """The person a rule names for `level` ('l1' | 'l2') when its kind is 'person', else None. Fetched fresh (not through the
    cached rule's related object) so a deactivated or deleted person is noticed straight away."""
    from apps.accounts.models import ApprovalWorkflowRule, User

    kind = rule.l1_approver_kind if level == 'l1' else rule.l2_approver_kind
    person_id = rule.l1_approver_user_id if level == 'l1' else rule.l2_approver_user_id
    if kind != ApprovalWorkflowRule.APPROVER_PERSON or not person_id:
        return None
    return User.objects.filter(pk=person_id).first()


def resolve_rule_approver(rule, level: str, employee: 'User') -> 'User | None':
    """Who one level ('l1' | 'l2') of a global rule resolves to for `employee`.

    'reporting_manager' at L1 is the dotted-line manager when there is one (services_manager_line.first_approver): these are daily
    requests. 'hr' resolves by relationship (resolve_approver). 'person' is the one named user: active, and
    never the requester themself. If the named L1 IS the requester, that level falls back to their reporting manager (they
    cannot approve their own request); any other unusable named person gives None, and the caller's existing fallback runs
    (for L2 that is resolve_approver_route), so a request is never left waiting on nobody.
    """
    kind = rule.l1_approver_kind if level == 'l1' else rule.l2_approver_kind
    if kind == rule.APPROVER_REPORTING_MANAGER and level == 'l1':
        from apps.accounts.services_manager_line import first_approver
        return first_approver(employee, rule.workflow_type)
    if kind != 'person':
        return resolve_approver(kind, employee)
    person = _named_person(rule, level)
    if person is not None and person.pk == employee.pk and level == 'l1':
        return resolve_approver('reporting_manager', employee)
    return _usable_override(person, employee)


def rule_stage_label(rule, level: str) -> str:
    """Text for a rule's L1 / L2 on a screen: 'Reporting manager', 'HR partner', or the named person's name."""
    kind = rule.l1_approver_kind if level == 'l1' else rule.l2_approver_kind
    if kind == 'person':
        person = _named_person(rule, level)
        return (person.full_name or person.email) if person is not None else 'A specific person (not chosen)'
    return rule.get_l1_approver_kind_display() if level == 'l1' else rule.get_l2_approver_kind_display()


def resolve_approval_chain(employee: 'User', workflow_type: str) -> tuple:
    """
    Return (l1_approver, l2_approver) for the given employee and workflow.

    Each level is decided on its own: a per-employee EmployeeApprovalOverride for that level wins, otherwise the global
    ApprovalWorkflowRule applies (as the override model documents: "if l1_override or l2_override is null, the global rule
    applies"). An override pointing at someone inactive counts as no override. A rule that follows the organisation chart has no
    overrides: L1 and L2 are never chosen by hand there.
    """
    from apps.accounts.models import ApprovalWorkflowRule, EmployeeApprovalOverride
    from apps.accounts.services_manager_line import first_approver, last_resort_approver, managers_above, next_level_approver

    rule = workflow_rule(workflow_type)
    if follows_org_chart(rule):
        line = managers_above(employee)
        first = first_approver(employee, workflow_type, line=line)
        second = next_level_approver(employee, workflow_type, first, line=line)
        return first, second or (last_resort_approver(employee, workflow_type) if first is None else None)

    override = EmployeeApprovalOverride.objects.filter(
        employee=employee, workflow_type=workflow_type,
    ).select_related('l1_override', 'l2_override').first()
    l1 = _usable_override(override.l1_override if override else None, employee)
    l2 = _usable_override(override.l2_override if override else None, employee)

    l1 = l1 or resolve_rule_approver(rule, 'l1', employee)
    if l2 is None and rule.l2_approver_kind == ApprovalWorkflowRule.APPROVER_NEXT_MANAGER:
        return l1, next_level_approver(employee, workflow_type, l1)
    if l2 is None and rule.l2_approver_kind == ApprovalWorkflowRule.APPROVER_DEPARTMENT_HEAD:
        from apps.accounts.services_department_head import department_head_approver
        return l1, department_head_approver(employee, workflow_type, l1)
    l2 = l2 or resolve_rule_approver(rule, 'l2', employee)
    if l2 is None:
        # The HR stage must never be left with nobody: fall back along the configured chain (reporting approver, branch HR,
        # company HR/admin). The manager is excluded because that is the first stage, not this one.
        from apps.accounts.services_reporting_line import resolve_approver_route
        l2 = resolve_approver_route(employee, exclude_sources=('reporting_manager',)).user
    return l1, l2


def resolve_employee_department_name(employee: 'User') -> str:
    """Best available department-equivalent NAME for this employee, for
    callers that compare against a plain string list — e.g.
    LeavePolicy.applicable_departments (a JSON list of name strings), or
    a free-text department filter UI. Walks resolve_employee_org_unit_chain()
    (self-first) and returns the name of the nearest unit marked
    `is_department_level=True`; falls back to the raw employee.department
    string AS-IS if no unit in the chain is marked, or the employee holds
    no current Position. Never re-validates the string against a master
    table — `Department` is retired, and even before that this
    deliberately preserved whatever raw value was there rather than
    silently dropping an unrecognized one (see this session's own Piece A
    note on User.department being an unvalidated free string)."""
    from apps.accounts.models import OrgUnit

    chain_ids = resolve_employee_org_unit_chain(employee)
    if chain_ids:
        marked = {
            u.id: u.name
            for u in OrgUnit.objects.filter(id__in=chain_ids, is_department_level=True)
        }
        for unit_id in chain_ids:
            if unit_id in marked:
                return marked[unit_id]
    return employee.department or ''


def resolve_employee_org_unit_chief(employee: 'User', *, chain: 'list | None' = None, chief_cache: 'dict | None' = None) -> 'User | None':
    """The department-level approver for `employee` — whoever currently
    holds the 'chief' Position for the nearest unit in their chain
    (self-first, via resolve_employee_org_unit_chain()), not necessarily
    their immediate Org Unit — a sub-unit with no chief of its own
    inherits its parent's. Replaces the retired Department.manager concept
    used by separation approval's Manager stage. Returns None if the
    employee holds no current Position, or no unit in their chain has a
    currently-placed chief."""
    from apps.accounts.models import Placement

    today = timezone.localdate()
    # `chain` and `chief_cache` are optional and only passed by the employee directory, which resolves a whole page of people:
    # the unit chain comes from the placement it already loaded, and each unit's chief is looked up once per page, not per row.
    # The cache stores each unit's actual chief (a plain org-unit fact, valid for whoever asks) — the "is this the employee
    # asking?" self-check happens on every call, outside the cache, so a unit's own chief still correctly walks up to find
    # THEIR OWN approver in the parent unit instead of being treated as a dead end.
    for unit_id in (chain if chain is not None else resolve_employee_org_unit_chain(employee)):
        if chief_cache is not None and unit_id in chief_cache:
            candidate = chief_cache[unit_id]
        else:
            chief_placement = (
                Placement.objects.filter(
                    position__org_unit_id=unit_id, position__is_chief=True, position__is_active=True,
                    employee__is_active=True, employee__login_disabled=False, effective_from__lte=today,
                )
                .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
                .select_related('employee')
                .first()
            )
            candidate = chief_placement.employee if chief_placement else None
            if chief_cache is not None:
                chief_cache[unit_id] = candidate
        if candidate is not None and candidate.pk != employee.pk:
            return candidate
    return None


def filter_queryset_by_department_name(qs, department_name: str, *, department_lookup: str = 'department'):
    """Narrow `qs` to rows belonging to `department_name` — for the
    attendance/assessments call sites that take a free-text department
    name off a filter UI (not an OrgUnit object) and apply a plain
    `qs.filter(department=department_name)` (or `employee__department=`
    for a queryset of a model with an `employee` FK to User).

    Preferred path: if `department_name` matches a real `OrgUnit` marked
    `is_department_level=True` (case-insensitively), resolve its members
    via `filter_users_by_org_unit()` (descendant-inclusive) and filter
    `qs` by that member-id set. Fallback: if nothing matches — the name
    was typed free-text and doesn't correspond to any marked unit — filter
    by the plain string as before (case-insensitively), so a typo'd or
    since-renamed name still behaves exactly as it did before this bridge
    existed, rather than silently matching nothing.

    `department_lookup` is the ORM path to the department string field
    relative to `qs`'s model: `'department'` when `qs` is a `User`
    queryset directly, `'employee__department'` when `qs`'s model has an
    `employee` FK to `User` instead.
    """
    from apps.accounts.models import OrgUnit, User

    # A department-level unit wins; otherwise ANY org unit with that name, since the Department column/filter now shows the
    # org unit (the legacy `department` text is blank for everyone hired onto a Position).
    units = OrgUnit.objects.filter(name__iexact=department_name)
    unit = units.filter(is_department_level=True).first() or units.first()
    if unit is None:
        return qs.filter(**{f'{department_lookup}__iexact': department_name})

    member_ids = filter_users_by_org_unit(User.objects.all(), unit).values_list('id', flat=True)
    if department_lookup == 'department':
        return qs.filter(id__in=member_ids)
    relation_prefix = department_lookup.rsplit('__', 1)[0]
    return qs.filter(**{f'{relation_prefix}_id__in': member_ids})


def employees_depending_on_department_flag(unit: 'OrgUnit') -> list:
    """Full names of every employee (in `unit`'s subtree) for whom
    `resolve_employee_department_name()` currently resolves to `unit.name`
    — i.e. `unit` is genuinely their nearest `is_department_level=True`
    ancestor right now, not just some unrelated unit that happens to be
    marked. Used to warn before un-marking a unit that's actually
    load-bearing for Leave Policy eligibility today, rather than letting
    that change go silent (see OrgUnitDetailView.put())."""
    from apps.accounts.models import User

    members = filter_users_by_org_unit(User.objects.all(), unit)
    return [u.full_name for u in members if resolve_employee_department_name(u) == unit.name]


def resolve_employee_org_unit_chain(employee: 'User') -> list:
    """The employee's current Position's OrgUnit id, plus every ancestor
    unit id walking up via OrgUnit.parent — self-inclusive, root-last.
    Used to check whether an OrgUnit-targeted announcement (or similar)
    should reach an employee placed in one of that unit's descendant
    sub-units, without needing to walk the tree downward from the target's
    side. Returns [] if the employee holds no current Position."""
    from apps.accounts.models import Placement

    today = timezone.localdate()
    placement = (
        Placement.objects.filter(employee=employee, effective_from__lte=today)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .select_related('position__org_unit')
        .first()
    )
    if not placement:
        return []
    chain = []
    unit = placement.position.org_unit
    seen = set()
    while unit is not None and unit.id not in seen:
        chain.append(unit.id)
        seen.add(unit.id)
        unit = unit.parent
    return chain


def filter_users_by_org_unit(users_qs, org_unit: 'OrgUnit'):
    """Narrow a User queryset to current members of `org_unit` OR any of
    its descendant units — the reverse direction of
    resolve_employee_org_unit_chain() (that resolves ONE employee's chain
    of units; this finds every User belonging to a GIVEN unit's subtree,
    for recipient-resolution callers like announcement delivery). Only the
    Position-derived membership applies here — OrgUnit has no legacy
    string equivalent to fall back to."""
    from apps.accounts.models import OrgUnit, Placement

    today = timezone.localdate()
    unit_ids = {org_unit.id}
    frontier = [org_unit.id]
    while frontier:
        children = list(OrgUnit.objects.filter(parent_id__in=frontier).values_list('id', flat=True))
        frontier = [c for c in children if c not in unit_ids]
        unit_ids.update(frontier)

    member_ids = (
        Placement.objects.filter(position__org_unit_id__in=unit_ids, effective_from__lte=today)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .values_list('employee_id', flat=True)
    )
    return users_qs.filter(id__in=member_ids)
