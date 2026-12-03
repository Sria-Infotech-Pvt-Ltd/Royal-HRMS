"""
Payroll Attendance approval rules, per-user payroll branch access, approver
reassignment and multi-branch processing.

  GET/PUT    payroll/approval-rules/            company default + per-branch rules (administrator)
  DELETE     payroll/approval-rules/<id>/
  GET/PUT    payroll/access-scopes/             per-user payroll branch access (administrator)
  DELETE     payroll/access-scopes/<user_id>/   back to own branch only
  GET        payroll/access-scopes/me/          the caller's own payroll scope
  POST       payroll/cycles/<id>/reassign-approver/   audited L1/L2 reassignment (administrator)
  POST       payroll/cycles/process-batch/      several branch cycles at once (preview, then confirm)

"Administrator" = superuser or company-wide settings.edit. A Branch Admin whose
role holds settings.edit may change only their own branch's approval rule and
reassign approvers on their own branch's cycles; the company default rule and
payroll branch access stay administrator-only, so nobody widens their own scope.
"""
import logging
import uuid

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, Role
from apps.branch.models import Branch
from apps.payroll.models import (
    ManagerAttendanceApproval, PayrollAccessScope, PayrollApprovalRule, PayrollCycle,
)
from apps.payroll.services_payroll_approval import (
    can_reassign_approvers, cycle_in_scope, is_company_admin, is_configured, manageable_rule_branch_ids,
    scope_summary,
)
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)
User = get_user_model()
Rule = PayrollApprovalRule


def _deny():
    return error('Only an administrator can change payroll approval settings.', http_status=403)


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


def _branch_pk(value):
    """Branch ids are integers."""
    return int(value) if str(value or '').isdigit() else None


def _active_user(value):
    pk = _uuid(value)
    return User.objects.filter(pk=pk, is_active=True).first() if pk else None


def _person(u):
    return {'id': str(u.pk), 'name': u.full_name, 'employee_id': u.employee_id} if u else None


def _audit(request, action, object_id, changes, branch=''):
    AuditLog.objects.create(user=request.user, action=action, module='payroll', object_id=str(object_id),
                            changes=changes, branch=branch, ip_address=get_client_ip(request))


# ── Approval rules ───────────────────────────────────────────────────────────

def _rule_out(r: Rule) -> dict:
    return {
        'id': str(r.pk),
        'branch': {'id': str(r.branch_id), 'branch_name': r.branch.branch_name} if r.branch_id else None,
        'l1_type': r.l1_type, 'l1_condition': r.l1_condition,
        'l1_role': {'id': r.l1_role_id, 'name': r.l1_role.display_name} if r.l1_role_id else None,
        'l1_user': _person(r.l1_user),
        'l2_type': r.l2_type,
        'l2_role': {'id': r.l2_role_id, 'name': r.l2_role.display_name} if r.l2_role_id else None,
        'l2_user': _person(r.l2_user),
        'updated_at': r.updated_at.isoformat(),
        'updated_by': r.updated_by.full_name if r.updated_by else None,
    }


def _rule_snapshot(r: Rule) -> dict:
    return {'l1_type': r.l1_type, 'l1_condition': r.l1_condition, 'l1_role': r.l1_role_id,
            'l1_user': str(r.l1_user_id) if r.l1_user_id else None, 'l2_type': r.l2_type,
            'l2_role': r.l2_role_id, 'l2_user': str(r.l2_user_id) if r.l2_user_id else None}


class PayrollApprovalRuleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ids = manageable_rule_branch_ids(request.user)
        if ids is not None and not ids:
            return _deny()
        rules = Rule.objects.select_related('branch', 'l1_role', 'l1_user', 'l2_role', 'l2_user', 'updated_by')
        if ids is not None:      # Branch Admin: the company default (read-only) and their own branch's rule
            rules = rules.filter(Q(branch__isnull=True) | Q(branch_id__in=ids))
        rows = sorted(rules, key=lambda r: (r.branch_id is not None, r.branch.branch_name if r.branch_id else ''))
        return success('Payroll approval rules.', {
            'rules': [{**_rule_out(r), 'editable': ids is None or r.branch_id in ids} for r in rows],
            'is_company_admin': ids is None,
            # Branch Admin: the branch(es) they may set a rule for (None = any branch).
            'editable_branches': None if ids is None else [
                {'id': str(b.pk), 'branch_name': b.branch_name} for b in Branch.objects.filter(pk__in=ids)],
            # Payroll Branch Access: System Admin and a Branch Admin whose role holds settings.edit.
            'can_manage_access': _can_manage_access(request.user),
            'access_branches': [
                {'id': str(b.pk), 'branch_name': b.branch_name}
                for b in Branch.objects.filter(status=Branch.STATUS_ACTIVE).order_by('branch_name')
            ] if _can_manage_access(request.user) else [],
        })

    def put(self, request):
        """Create or replace the rule for a branch (branch_id empty = company default).
        Applies only to cycles created afterwards."""
        ids = manageable_rule_branch_ids(request.user)
        if ids is not None and not ids:
            return _deny()
        d = request.data
        branch = None
        if d.get('branch_id'):
            pk = _branch_pk(d['branch_id'])
            branch = Branch.objects.filter(pk=pk, status=Branch.STATUS_ACTIVE).first() if pk else None
            if branch is None:
                return error('Branch not found or inactive.')
        if ids is not None and (branch is None or branch.pk not in ids):
            return error('You can only set the payroll approval rule for your own branch.', http_status=403)

        l1_type, l2_type = d.get('l1_type'), d.get('l2_type')
        if l1_type not in dict(Rule.L1_CHOICES):
            return error('Choose who approves L1.')
        if l2_type not in dict(Rule.L2_CHOICES):
            return error('Choose who approves L2.')
        condition = d.get('l1_condition') or Rule.CONDITION_ALL
        if condition not in dict(Rule.CONDITION_CHOICES):
            return error('Choose whether all approvers or any one approver must approve L1.')

        def role_for(key, level):
            role = Role.objects.filter(pk=d.get(key), is_active=True).first() if str(d.get(key) or '').isdigit() else None
            return role, (None if role else f'Select an active role for {level}.')

        l1_role = l1_user = l2_role = l2_user = None
        if l1_type == Rule.L1_ROLE:
            l1_role, problem = role_for('l1_role_id', 'L1')
            if problem:
                return error(problem)
        if l1_type == Rule.L1_EMPLOYEE:
            l1_user = _active_user(d.get('l1_user_id'))
            if l1_user is None:
                return error('Select an active employee as the L1 approver.')
            condition = Rule.CONDITION_ALL
        if l2_type == Rule.L2_ROLE:
            l2_role, problem = role_for('l2_role_id', 'L2')
            if problem:
                return error(problem)
        if l2_type == Rule.L2_EMPLOYEE:
            l2_user = _active_user(d.get('l2_user_id'))
            if l2_user is None:
                return error('Select an active employee as the L2 approver.')

        key = str(branch.pk) if branch else 'company'
        with transaction.atomic():
            rule = Rule.objects.select_for_update().filter(scope_key=key).first()
            before = _rule_snapshot(rule) if rule else None
            if rule is None:
                rule = Rule(scope_key=key, branch=branch)
            rule.l1_type, rule.l1_condition, rule.l1_role, rule.l1_user = l1_type, condition, l1_role, l1_user
            rule.l2_type, rule.l2_role, rule.l2_user = l2_type, l2_role, l2_user
            rule.updated_by = request.user
            rule.save()
        _audit(request, 'payroll_approval_rule_saved', rule.pk,
               {'branch': branch.branch_name if branch else 'company default', 'before': before,
                'after': _rule_snapshot(rule)}, branch.branch_name if branch else '')
        rule = Rule.objects.select_related('branch', 'l1_role', 'l1_user', 'l2_role', 'l2_user',
                                           'updated_by').get(pk=rule.pk)
        return success('Payroll approval rule saved. It applies to payroll cycles created from now on.',
                       _rule_out(rule))


class PayrollPeopleSearchView(APIView):
    """GET /payroll/approval-rules/people/?q=&purpose=rules|access|reassign[&cycle=<id>]

    Type-to-search for the employee dropdowns of the payroll approval screens
    (the employee directory caps a page at 50, newest first). Each purpose
    keeps the permission of the screen it serves:
      rules    — may change a payroll approval rule (company admin / Branch Admin
                 with settings.edit for their branch);
      access   — may set Payroll Branch Access (company admin only);
      reassign — may reassign approvers on that cycle.
    Results: active employees by name or employee ID (max 20) — every branch
    for a company admin, otherwise their own branch plus Payroll Branch Access
    branches. Only name, employee ID and branch are returned."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.db.models import Q
        from apps.payroll.services_payroll_approval import salary_branch_names

        user = request.user
        purpose = request.query_params.get('purpose', 'rules')
        if purpose == 'rules':
            ids = manageable_rule_branch_ids(user)
            allowed = ids is None or bool(ids)
        elif purpose == 'access':
            allowed = _can_manage_access(user)
        elif purpose == 'reassign':
            pk = _uuid(request.query_params.get('cycle'))
            cycle = PayrollCycle.objects.filter(pk=pk).first() if pk else None
            allowed = cycle is not None and can_reassign_approvers(user, cycle)
        else:
            return error('Unknown purpose.')
        if not allowed:
            return _deny()

        q = (request.query_params.get('q') or '').strip()
        if not q:
            return success('People.', [])
        people = (User.objects.filter(is_active=True).exclude(employee_id='')
                  .filter(Q(full_name__icontains=q) | Q(employee_id__icontains=q)))
        names = None if is_company_admin(user) else salary_branch_names(user)
        if names is not None:
            people = people.filter(branch__in=names)
        rows = people.order_by('full_name', 'employee_id').values('pk', 'full_name', 'employee_id', 'branch')[:20]
        return success('People.', [{'id': str(r['pk']), 'name': r['full_name'] or '', 'employee_id': r['employee_id'] or '',
                                    'branch': r['branch'] or ''} for r in rows])


class PayrollApprovalRuleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        ids = manageable_rule_branch_ids(request.user)
        if ids is not None and not ids:
            return _deny()
        rule = get_object_or_404(Rule.objects.select_related('branch'), pk=pk)
        if ids is not None and rule.branch_id not in ids:
            return error('You can only remove the payroll approval rule of your own branch.', http_status=403)
        label = rule.branch.branch_name if rule.branch_id else 'company default'
        _audit(request, 'payroll_approval_rule_removed', rule.pk, {'branch': label, 'rule': _rule_snapshot(rule)},
               rule.branch.branch_name if rule.branch_id else '')
        rule.delete()
        return success('Payroll approval rule removed. Cycles already created keep their approvers.')


# ── Per-user payroll branch access ───────────────────────────────────────────

def _scope_out(s: PayrollAccessScope) -> dict:
    return {
        'user': _person(s.user) | {'branch': s.user.branch},
        'scope': s.scope,
        'branches': [{'id': str(b.pk), 'branch_name': b.branch_name} for b in s.branches.all()],
        'updated_at': s.updated_at.isoformat(),
        'updated_by': s.updated_by.full_name if s.updated_by else None,
    }


def _can_manage_access(user) -> bool:
    """Who may set Payroll Branch Access: company administrators (System Admin)
    only. It now opens other branches' salaries and adjustments too, so a Branch
    Admin (even with settings.edit) can't grant it — nor widen their own access.
    Existing assignments are kept."""
    return is_company_admin(user)


class PayrollAccessScopeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _can_manage_access(request.user):
            return _deny()
        rows = (PayrollAccessScope.objects.select_related('user', 'updated_by').prefetch_related('branches')
                .exclude(scope=PayrollAccessScope.SCOPE_OWN).order_by('user__full_name'))
        return success('Payroll access.', [_scope_out(s) for s in rows])

    def put(self, request):
        """Set one user's payroll branch access. It widens branches only: the
        user still needs payroll permissions, and gets no approval rights."""
        if not _can_manage_access(request.user):
            return _deny()
        user = _active_user(request.data.get('user_id'))
        if user is None:
            return error('Select an active employee.')
        scope = request.data.get('scope')
        if scope not in dict(PayrollAccessScope.SCOPE_CHOICES):
            return error('Choose own branch, selected branches or all branches.')
        branches = []
        if scope == PayrollAccessScope.SCOPE_SELECTED:
            ids = [_branch_pk(x) for x in (request.data.get('branch_ids') or [])]
            if not ids or None in ids:
                return error('Select at least one branch.')
            branches = list(Branch.objects.filter(pk__in=ids, status=Branch.STATUS_ACTIVE))
            if len(branches) != len(set(ids)):
                return error('One or more branches were not found or are inactive.')
        with transaction.atomic():
            row, _ = PayrollAccessScope.objects.select_for_update().get_or_create(user=user)
            before = {'scope': row.scope, 'branches': sorted(b.branch_name for b in row.branches.all())}
            row.scope = scope
            row.updated_by = request.user
            row.save()
            row.branches.set(branches)
        _audit(request, 'payroll_access_scope_changed', user.pk,
               {'employee': user.employee_id, 'before': before,
                'after': {'scope': scope, 'branches': sorted(b.branch_name for b in branches)}})
        return success('Payroll access updated.', _scope_out(row))


class PayrollAccessScopeDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, user_id):
        if not _can_manage_access(request.user):
            return _deny()
        row = PayrollAccessScope.objects.filter(user_id=_uuid(user_id)).select_related('user').first()
        if row is None:
            return error('This user already has own-branch payroll access only.', http_status=404)
        _audit(request, 'payroll_access_scope_changed', row.user_id,
               {'employee': row.user.employee_id,
                'before': {'scope': row.scope, 'branches': sorted(b.branch_name for b in row.branches.all())},
                'after': {'scope': PayrollAccessScope.SCOPE_OWN, 'branches': []}})
        row.delete()
        return success('Payroll access reset to own branch only.')


class MyPayrollScopeView(APIView):
    """The caller's payroll branches (for the branch picker on payroll screens)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not (has_perm(request.user, 'payroll.view') or has_perm(request.user, 'payroll.edit')):
            return error('Access denied.', http_status=403)
        return success('Payroll access.', scope_summary(request.user))


# ── Approver reassignment ────────────────────────────────────────────────────

class ReassignApproverView(APIView):
    """An administrator replaces an L1 or L2 approver on a pending cycle (e.g.
    the approver left or is inactive). It never approves anything itself."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        cycle = get_object_or_404(PayrollCycle.objects.select_related('branch'), pk=pk)
        if not can_reassign_approvers(request.user, cycle):
            return error('Only an administrator can reassign payroll approvers '
                         '(a Branch Admin: for their own branch).', http_status=403)
        if cycle.status != PayrollCycle.STATUS_ATTENDANCE_PENDING:
            return error('Approvers can only be reassigned while attendance approval is pending.')
        reason = str(request.data.get('reason') or '').strip()
        if not reason:
            return error('Give a reason for the reassignment.')
        target = _active_user(request.data.get('user_id'))
        if target is None:
            return error('Select an active employee as the new approver.')
        level = str(request.data.get('level') or '').upper()
        branch_label = cycle.branch.branch_name if cycle.branch else ''

        if level == 'L1':
            if cycle.attendance_approved_by_l1_id:
                return error('L1 approval is already complete for this cycle.')
            with transaction.atomic():
                row = (ManagerAttendanceApproval.objects.select_for_update(of=('self',)).select_related('manager')
                       .filter(cycle=cycle, pk=_uuid(request.data.get('approval_id'))).first())
                if row is None:
                    return error('Approval row not found.', http_status=404)
                if row.approved_at:
                    return error('This approver has already approved.')
                if row.manager_id == target.pk:
                    return error('This person is already the approver.')
                previous = row.manager
                existing = ManagerAttendanceApproval.objects.filter(cycle=cycle, manager=target).first()
                if existing is not None:
                    if existing.approved_at or existing.employee_ids is None or row.employee_ids is None:
                        return error('This person is already an approver on this cycle. Choose someone else.')
                    # Merge: the target now signs off both groups of employees.
                    existing.employee_ids = sorted(set(existing.employee_ids) | set(row.employee_ids))
                    existing.save(update_fields=['employee_ids', 'updated_at'])
                    row.delete()
                    row = existing
                else:
                    if row.reassigned_from_id is None and previous is not None:
                        row.reassigned_from = previous
                    row.manager = target
                    row.save(update_fields=['manager', 'reassigned_from', 'updated_at'])
            changes = {'level': 'L1', 'from': _person(previous), 'to': _person(target), 'reason': reason,
                       'employee_count': len(row.employee_ids or [])}
        elif level == 'L2':
            if not is_configured(cycle):
                return error('This cycle uses the original approval workflow: L2 is approved by '
                             'payroll administrators of the branch and cannot be reassigned.')
            if cycle.attendance_approved_by_l2_id:
                return error('L2 approval is already recorded.')
            cfg = dict(cycle.approval_config)
            changes = {'level': 'L2', 'from': {'type': cfg.get('l2_type'), 'role_id': cfg.get('l2_role_id'),
                                               'user_id': cfg.get('l2_user_id')},
                       'to': _person(target), 'reason': reason}
            cfg.update({'l2_type': Rule.L2_EMPLOYEE, 'l2_user_id': str(target.pk), 'l2_role_id': None})
            cycle.approval_config = cfg
            cycle.save(update_fields=['approval_config', 'updated_at'])
        else:
            return error('level must be "L1" or "L2".')

        _audit(request, 'payroll_approver_reassigned', cycle.pk, changes, branch_label)
        try:   # tell only the new approver
            from apps.payroll.notifications import _notify
            month = cycle.cycle_start.strftime('%B %Y')
            _notify(target, 'Payroll Approval Assigned',
                    f'You have been assigned as the {level} attendance approver for {month} payroll'
                    f'{" (" + branch_label + ")" if branch_label else ""}.', str(cycle.pk))
        except Exception:
            logger.exception('Failed to notify reassigned approver for cycle %s', cycle.pk)
        return success('Approver reassigned.', changes)


# ── Multi-branch processing ──────────────────────────────────────────────────

def _readiness(cycle) -> dict:
    out = {'cycle_id': str(cycle.pk), 'branch': cycle.branch.branch_name if cycle.branch else 'Company-wide',
           'cycle_start': str(cycle.cycle_start), 'cycle_end': str(cycle.cycle_end), 'status': cycle.status}
    if cycle.status == PayrollCycle.STATUS_ATTENDANCE_APPROVED:
        out['ready'], out['reason'] = True, ''
    elif cycle.status == PayrollCycle.STATUS_ATTENDANCE_PENDING:
        out['ready'] = False
        out['reason'] = ('L2 approval pending' if cycle.attendance_approved_by_l1_id else 'L1 approval pending')
    elif cycle.status in (PayrollCycle.STATUS_PROCESSING, PayrollCycle.STATUS_PAYSLIPS_GENERATED,
                          PayrollCycle.STATUS_QUERY_WINDOW_OPEN, PayrollCycle.STATUS_PAID,
                          PayrollCycle.STATUS_CLOSED):
        out['ready'], out['reason'] = False, 'Already processed'
    else:
        out['ready'], out['reason'] = False, cycle.get_status_display()
    return out


class BatchProcessPayrollView(APIView):
    """Process several branch cycles together. Without `confirm` it only reports
    which branches are ready (attendance fully approved) and which are not;
    with `confirm` it processes the ready ones and never the others."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can process payroll.', http_status=403)
        ids = request.data.get('cycle_ids')
        if not isinstance(ids, list) or not ids:
            return error('Select at least one branch payroll cycle.')
        pks = {_uuid(x) for x in ids}
        if None in pks:
            return error('Invalid payroll cycle.')
        cycles = list(PayrollCycle.objects.filter(pk__in=pks).select_related('branch').order_by('branch__branch_name'))
        if len(cycles) != len(pks) or not all(cycle_in_scope(request.user, c) for c in cycles):
            return error('One or more payroll cycles were not found in your payroll access.', http_status=404)

        report = [_readiness(c) for c in cycles]
        if not request.data.get('confirm'):
            return success('Branch readiness.', {'cycles': report})

        from apps.payroll.views.cycles import PayrollAlreadyProcessing, process_payroll_cycle
        by_id = {str(c.pk): c for c in cycles}
        for row in report:
            if not row['ready']:
                row['processed'] = False
                continue
            cycle = by_id[row['cycle_id']]
            try:
                result = process_payroll_cycle(cycle)
            except PayrollAlreadyProcessing:
                row.update(processed=False, reason='Already being processed')
                continue
            except Exception:
                logger.exception('Batch payroll processing failed for cycle %s', cycle.pk)
                row.update(processed=False, reason='Processing failed — try this branch on its own')
                continue
            row.update(processed=True, payslip_count=result['created_count'], skipped=result['skipped'])
            _audit(request, 'payroll_cycle_processed', cycle.pk,
                   {'is_reprocess': False, 'payslip_count': result['created_count'],
                    'skipped_count': len(result['skipped']), 'batch': True},
                   cycle.branch.branch_name if cycle.branch else '')
        done = sum(1 for r in report if r.get('processed'))
        return success(f'Payroll processed for {done} branch(es).', {'cycles': report})
