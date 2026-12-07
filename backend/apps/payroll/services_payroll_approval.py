"""
Payroll branch scope and Payroll Attendance approval rules.

Branch scope — which branches' payroll a user may see and run:
  * company admins (superuser / settings.edit): every branch, as before;
  * everyone else: their own branch, widened only by a PayrollAccessScope row
    an administrator assigned to them (selected branches, or all branches).
  Scope never replaces the payroll permissions (payroll.view / payroll.edit
  are still checked by each view) and grants no approval rights.

Approval rules — cycles created while a PayrollApprovalRule applies copy the
rule into cycle.approval_config and get one ManagerAttendanceApproval row per
L1 approver, listing the employees that approver signs off. Cycles without a
config keep the original workflow (one row per manager-role user, all must
approve, payroll.edit holders do L2).
"""
from __future__ import annotations

from collections import defaultdict

from django.db.models import Q

from django.contrib.auth import get_user_model

from core.permissions import has_perm
from apps.branch.models import Branch
from apps.payroll.models import (
    ManagerAttendanceApproval,
    PayrollAccessScope,
    PayrollApprovalRule,
    PayrollCycle,
    PayrollSettings,
)

User = get_user_model()

Rule = PayrollApprovalRule


# ── Payroll branch scope ─────────────────────────────────────────────────────

def is_company_admin(user) -> bool:
    """Same signal as views/cycles._is_admin: unrestricted across branches."""
    return bool(getattr(user, 'is_superuser', False) or has_perm(user, 'settings.edit'))


def manageable_rule_branch_ids(user):
    """Which Payroll Attendance approval rules `user` may change.
    None = all, including the company default (company admin); a set of
    Branch ids = only those branches' rules (a Branch Admin whose role holds
    settings.edit: their own branch); empty set = none. Payroll branch access
    (PayrollAccessScope) stays company-admin only and is not covered here."""
    if is_company_admin(user):
        return None
    from core.permissions import can_edit_settings
    if not can_edit_settings(user) or not user.branch:
        return set()
    own = (Branch.objects.filter(branch_name=user.branch, status=Branch.STATUS_ACTIVE)
           .values_list('pk', flat=True).first())
    return {own} if own else set()


def can_reassign_approvers(user, cycle) -> bool:
    """Company admin: any cycle; Branch Admin with settings.edit: own branch's cycles."""
    ids = manageable_rule_branch_ids(user)
    return ids is None or (cycle.branch_id is not None and cycle.branch_id in ids)


def payroll_branch_ids(user):
    """None = every branch of the company; otherwise the set of Branch ids."""
    if is_company_admin(user):
        return None
    ids = set()
    if user.branch:
        own = (Branch.objects.filter(branch_name=user.branch, status=Branch.STATUS_ACTIVE)
               .values_list('pk', flat=True).first())
        if own:
            ids.add(own)
    scope = PayrollAccessScope.objects.filter(user=user).first()
    if scope is not None:
        if scope.scope == PayrollAccessScope.SCOPE_ALL:
            return None
        if scope.scope == PayrollAccessScope.SCOPE_SELECTED:
            ids |= set(scope.branches.filter(status=Branch.STATUS_ACTIVE).values_list('pk', flat=True))
    return ids


def cycle_in_scope(user, cycle) -> bool:
    """A company-wide cycle (no branch) needs all-branch scope."""
    ids = payroll_branch_ids(user)
    return ids is None or (cycle.branch_id is not None and cycle.branch_id in ids)


def scope_cycles(user, qs):
    ids = payroll_branch_ids(user)
    return qs if ids is None else qs.filter(branch_id__in=ids)


def scope_branch_names(user):
    """None = every branch; otherwise the branch names in scope (User.branch is a name)."""
    ids = payroll_branch_ids(user)
    if ids is None:
        return None
    return set(Branch.objects.filter(pk__in=ids).values_list('branch_name', flat=True))


def scope_summary(user) -> dict:
    """What the payroll screens show: the user's scope and the branches in it."""
    ids = payroll_branch_ids(user)
    branches = Branch.objects.filter(status=Branch.STATUS_ACTIVE).order_by('branch_name')
    if ids is not None:
        branches = branches.filter(pk__in=ids)
    row = PayrollAccessScope.objects.filter(user=user).first()
    scope = 'all' if ids is None else (row.scope if row else PayrollAccessScope.SCOPE_OWN)
    return {
        'scope': scope,
        'company_wide': ids is None,
        'branches': [{'id': str(b.pk), 'branch_name': b.branch_name, 'branch_code': b.branch_code}
                     for b in branches],
    }


# ── Cycle population / duplicate payroll ─────────────────────────────────────

def payroll_rules_apply(cycle) -> bool:
    """True when the cycle starts on/after Payroll Settings → 'LOP & proration
    rules from' (leave LOP, joining / last-day proration, final-month pay)."""
    if not hasattr(cycle, '_payroll_rules_apply'):
        from apps.payroll.models import PayrollSettings
        start = PayrollSettings.objects.values_list('lop_rules_from', flat=True).first()
        cycle._payroll_rules_apply = bool(start) and cycle.cycle_start >= start
    return cycle._payroll_rules_apply


def cycle_population(cycle):
    """Employees a cycle covers (the original Process Payroll population).
    Under the new payroll rules it also covers employees deactivated after an
    approved separation whose last working day falls in the cycle (their final
    month); their login stays disabled."""
    active = Q(is_active=True)
    if payroll_rules_apply(cycle):
        from apps.hrms.models import SEP_APPROVED, SeparationRequest
        active |= Q(pk__in=SeparationRequest.objects.filter(
            status=SEP_APPROVED,
            proposed_last_working_day__range=(cycle.cycle_start, cycle.cycle_end),
        ).values('employee_id'))
    qs = User.objects.filter(active).exclude(role__name__in=['system_admin']).select_related('role')
    if cycle.branch_id:
        qs = qs.filter(branch=cycle.branch.branch_name)
    return qs


def overlapping_cycles(cycle_start, cycle_end):
    return (PayrollCycle.objects.filter(cycle_start__lte=cycle_end, cycle_end__gte=cycle_start)
            .exclude(status=PayrollCycle.STATUS_CANCELLED))


def employees_paid_in_other_cycles(cycle):
    """Employee ids that already have a payslip in another active cycle for an
    overlapping period — processing them again would pay them twice."""
    from apps.payroll.models import EmployeePayslip
    others = overlapping_cycles(cycle.cycle_start, cycle.cycle_end).exclude(pk=cycle.pk)
    return set(EmployeePayslip.objects.filter(cycle__in=others).values_list('employee_id', flat=True))


# ── Approval rules ───────────────────────────────────────────────────────────

def rule_for(branch):
    """The branch's own rule, else the company default, else None (original workflow)."""
    if branch is not None:
        rule = Rule.objects.filter(branch=branch).first()
        if rule is not None:
            return rule
    return Rule.objects.filter(branch__isnull=True).first()


def seed_configured_approvals(cycle) -> bool:
    """Copy the applicable rule onto a new cycle and create its L1 rows.
    Returns False when no rule applies (caller keeps the original seeding)."""
    rule = rule_for(cycle.branch)
    if rule is None:
        return False
    employees = list(cycle_population(cycle))
    every = [str(e.pk) for e in employees]
    rows = []
    l2_only = []
    if rule.l1_type == Rule.L1_REPORTING_MANAGER:
        groups = defaultdict(list)
        for e in employees:
            groups[e.reporting_manager_id].append(str(e.pk))
        # Employees with no reporting manager at all (typically the branch head)
        # are reviewed at L2, which covers everyone in the cycle. Without an L2
        # stage they form an unassigned row an administrator must reassign.
        unmanaged = groups.pop(None, [])
        if unmanaged and requires_l2():
            l2_only = unmanaged
        elif unmanaged:
            groups[None] = unmanaged
        rows = [ManagerAttendanceApproval(cycle=cycle, manager_id=mid, employee_ids=ids)
                for mid, ids in groups.items()]
    elif rule.l1_type == Rule.L1_ROLE:
        users = User.objects.filter(is_active=True, role_id=rule.l1_role_id) if rule.l1_role_id else User.objects.none()
        if cycle.branch_id:
            users = users.filter(branch=cycle.branch.branch_name)
        rows = [ManagerAttendanceApproval(cycle=cycle, manager=u, employee_ids=every) for u in users]
    else:
        rows = [ManagerAttendanceApproval(cycle=cycle, manager_id=rule.l1_user_id, employee_ids=every)]
    if not rows:                                   # nobody found: blocked until reassigned
        rows = [ManagerAttendanceApproval(cycle=cycle, manager=None, employee_ids=every)]
    ManagerAttendanceApproval.objects.bulk_create(rows)
    cycle.approval_config = {
        'rule_id': str(rule.pk),
        'rule_scope': 'branch' if rule.branch_id else 'company',
        'l1_type': rule.l1_type,
        'l1_condition': Rule.CONDITION_ALL if rule.l1_type == Rule.L1_EMPLOYEE else rule.l1_condition,
        'l1_role_id': rule.l1_role_id,
        'l1_user_id': str(rule.l1_user_id) if rule.l1_user_id else None,
        'l2_type': rule.l2_type,
        'l2_role_id': rule.l2_role_id,
        'l2_user_id': str(rule.l2_user_id) if rule.l2_user_id else None,
        'l2_only_employee_count': len(l2_only),
    }
    cycle.save(update_fields=['approval_config', 'updated_at'])
    return True


def is_configured(cycle) -> bool:
    return cycle.approval_config is not None


def requires_l2() -> bool:
    s = PayrollSettings.objects.first()
    return bool(s and s.approval_levels == PayrollSettings.APPROVAL_L1_L2)


def l1_condition(cycle) -> str:
    return (cycle.approval_config or {}).get('l1_condition', Rule.CONDITION_ALL)


def l1_is_complete(cycle) -> bool:
    rows = ManagerAttendanceApproval.objects.filter(cycle=cycle)
    if l1_condition(cycle) == Rule.CONDITION_ANY:
        return rows.filter(approved_at__isnull=False).exists()
    return rows.exists() and not rows.filter(approved_at__isnull=True).exists()


def l1_blocked_rows(cycle):
    """Pending rows nobody can approve (no approver, or approver inactive)."""
    return [r for r in ManagerAttendanceApproval.objects.filter(cycle=cycle, approved_at__isnull=True)
            .select_related('manager') if r.manager is None or not r.manager.is_active]


def l2_approvers(cycle) -> list:
    """Users who may give L2 on a configured cycle (empty = stage blocked)."""
    cfg = cycle.approval_config or {}
    kind = cfg.get('l2_type')
    if kind == Rule.L2_EMPLOYEE:
        return list(User.objects.filter(pk=cfg.get('l2_user_id'), is_active=True)) if cfg.get('l2_user_id') else []
    if kind == Rule.L2_BRANCH_ADMIN:
        if not cycle.branch_id:
            return []                    # a company-wide cycle has no single branch admin
        return list(User.objects.filter(is_active=True, role__can_manage_branch=True,
                                        branch=cycle.branch.branch_name))
    if kind == Rule.L2_ROLE and cfg.get('l2_role_id'):
        qs = User.objects.filter(is_active=True, role_id=cfg['l2_role_id'])
        if cycle.branch_id:
            qs = qs.filter(branch=cycle.branch.branch_name)
        return list(qs)
    return []


def can_approve_l2(user, cycle) -> bool:
    if is_configured(cycle):
        return any(u.pk == user.pk for u in l2_approvers(cycle))
    # Original workflow: payroll.edit holders, now limited to their payroll scope.
    allowed = getattr(user, 'is_superuser', False) or has_perm(user, 'payroll.edit')
    return bool(allowed and cycle_in_scope(user, cycle))


def visible_employee_ids(user, cycle):
    """Whose attendance `user` may review on this cycle: None = the whole cycle,
    otherwise a set of User ids (empty set = no access)."""
    if has_perm(user, 'payroll.edit') and cycle_in_scope(user, cycle):
        return None
    if is_configured(cycle) and can_approve_l2(user, cycle):
        return None
    row = ManagerAttendanceApproval.objects.filter(cycle=cycle, manager=user).first()
    if row is not None and row.employee_ids is not None:
        return {str(x) for x in row.employee_ids}
    if row is not None or (not is_configured(cycle) and user.role and user.role.can_manage_team):
        lead = (row.reassigned_from_id if row is not None and row.reassigned_from_id else user.pk)
        return {str(x) for x in User.objects.filter(reporting_manager_id=lead).values_list('pk', flat=True)}
    return set()


def approval_status(cycle, user) -> dict:
    """Approval details for the approval screens (rule-based cycles)."""
    cfg = cycle.approval_config or {}
    rows = list(ManagerAttendanceApproval.objects.filter(cycle=cycle).select_related('manager'))
    approvers = l2_approvers(cycle) if cfg else []
    blocked = [r for r in rows if r.approved_at is None and (r.manager is None or not r.manager.is_active)]
    return {
        'mode': 'configured' if cfg else 'legacy',
        'l1_type': cfg.get('l1_type'),
        'l1_condition': cfg.get('l1_condition', Rule.CONDITION_ALL),
        'l1_blocked': [{'id': str(r.pk), 'employee_count': len(r.employee_ids or []),
                        'reason': 'No approver found' if r.manager is None else f'{r.manager.full_name} is inactive'}
                       for r in blocked],
        'l2_only_employee_count': cfg.get('l2_only_employee_count', 0),
        'l2_required': requires_l2(),
        'l2_type': cfg.get('l2_type'),
        'l2_approvers': [{'id': str(u.pk), 'name': u.full_name} for u in approvers],
        'l2_blocked': bool(cfg) and requires_l2() and not approvers,
        # Only while L2 is still actually needed on this cycle.
        'current_user_can_l2': (requires_l2() and cycle.status == PayrollCycle.STATUS_ATTENDANCE_PENDING
                                and not cycle.attendance_approved_by_l2_id and can_approve_l2(user, cycle)),
        'can_reassign': (can_reassign_approvers(user, cycle)
                         and cycle.status == PayrollCycle.STATUS_ATTENDANCE_PENDING),
    }


def notification_recipients(cycle, level: str) -> list:
    """Who to notify on a rule-based cycle (L1 row approvers / L2 approvers)."""
    if level == 'L1':
        ids = (ManagerAttendanceApproval.objects.filter(cycle=cycle, manager__isnull=False)
               .values_list('manager_id', flat=True))
        return list(User.objects.filter(pk__in=ids, is_active=True))
    return l2_approvers(cycle)


def cycles_in_scope_q(user):
    """Q filter for cycles within the user's payroll branch access."""
    from django.db.models import Q
    ids = payroll_branch_ids(user)
    # An explicit always-true condition: an empty Q() is dropped when OR-ed.
    return Q(pk__isnull=False) if ids is None else Q(branch_id__in=ids)


def employee_branch_in_scope(user, employee) -> bool:
    names = scope_branch_names(user)
    return names is None or (bool(employee.branch) and employee.branch in names)


def salary_branch_names(user):
    """Branches whose salaries and adjustments `user` may manage (with payroll
    permissions): None = every branch (company admin, or "All branches" in
    Payroll Branch Access); otherwise their own branch plus the branches given
    in Payroll Branch Access."""
    if is_company_admin(user):
        return None
    names = scope_branch_names(user)
    if names is None:
        return None
    own = (getattr(user, 'branch', '') or '').strip()
    return set(names) | ({own} if own else set())


def salary_employee_in_scope(user, employee) -> bool:
    """Own branch exactly as before, or a branch given in Payroll Branch Access."""
    if (employee.branch or '') == (getattr(user, 'branch', '') or ''):
        return True
    names = salary_branch_names(user)
    return names is None or (bool(employee.branch) and employee.branch in names)
