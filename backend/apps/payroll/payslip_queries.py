"""Who sees and answers an employee's payslip query: defined once.

The query list, the answer action and the "new query" notice all use these rules, so nobody is told about a query they cannot open,
and nobody can open one they were not meant to see.

- Company-wide payroll admins (superuser, or payroll.edit together with settings.edit) see every query.
- Branch payroll HR (payroll.edit without settings.edit) and branch HR / branch admins holding payroll.query_respond see the
  queries on their own branch's payroll cycles only. A company-wide cycle (no branch) is for the company-wide admins only.
- Nobody answers a query they raised themselves (segregation of duties: HR querying their own pay is answered by someone else).
"""
from __future__ import annotations

from django.db.models import Q

QUERY_PERMISSION = 'payroll.query_respond'
QUERIES_PATH = '/dashboard/approvals?section=payslip_queries'


def _has(user, codename: str) -> bool:
    from core.permissions import has_perm

    return has_perm(user, codename)


def _is_usable(user) -> bool:
    return bool(user and getattr(user, 'pk', None) and getattr(user, 'is_active', False))


def answers_all_branches(user) -> bool:
    return _is_usable(user) and (getattr(user, 'is_superuser', False) or (_has(user, 'payroll.edit') and _has(user, 'settings.edit')))


def can_answer_queries(user) -> bool:
    """Whether this person has a payslip-query queue at all (it may still be empty)."""
    return _is_usable(user) and (answers_all_branches(user) or _has(user, 'payroll.edit') or _has(user, QUERY_PERMISSION))


def answerable_queries_q(user) -> Q:
    """Filter for PayslipQuery rows this person may see and answer. Default-deny: matches nothing for anyone else."""
    if answers_all_branches(user):
        return ~Q(raised_by=user)
    branch = (getattr(user, 'branch', '') or '').strip()
    if not can_answer_queries(user) or not branch:
        return Q(pk__in=[])
    return Q(payslip__cycle__branch__branch_name=branch) & ~Q(raised_by=user)


def can_answer(user, query) -> bool:
    from apps.payroll.models import PayslipQuery

    return PayslipQuery.objects.filter(answerable_queries_q(user), pk=query.pk).exists()


def query_answerers(query):
    """Active people who may answer this query: who the "new query" notice goes to."""
    from django.contrib.auth import get_user_model
    from core.access import users_with_permission

    User = get_user_model()
    cycle = query.payslip.cycle
    candidates = User.objects.filter(
        Q(is_superuser=True) | users_with_permission('payroll.edit') | users_with_permission(QUERY_PERMISSION),
        is_active=True, login_disabled=False,
    ).exclude(pk=query.raised_by_id).distinct()
    if cycle.branch_id is None:
        return [user for user in candidates if answers_all_branches(user)]
    return [user for user in candidates if answers_all_branches(user) or (user.branch or '').strip() == cycle.branch.branch_name]
