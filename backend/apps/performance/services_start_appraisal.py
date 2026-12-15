"""HR "Start appraisal": open the active cycle's reviews for chosen employees up front, instead of each review appearing only when
the employee or their manager first opens it. One review per employee per cycle (the table is unique on both), so starting twice,
or after some reviews already exist, only adds the missing ones."""
from __future__ import annotations

from django.db import transaction
from django.db.models import Count, QuerySet

from apps.accounts.models import AuditLog, User

from .managers import resolve_manager
from .models import PerformanceReview

SCOPE_ALL = 'all'
SCOPE_BRANCH = 'branch'
SCOPE_EMPLOYEES = 'employees'
SCOPE_MODES = (SCOPE_ALL, SCOPE_BRANCH, SCOPE_EMPLOYEES)
MAX_LISTED = 50          # people named in the "no manager" warning; the full count is always returned


def _active_people() -> QuerySet:
    """Everyone who can be appraised: an active account with an employee code."""
    return User.objects.filter(is_active=True).exclude(employee_id='')


def _in_scope(people: QuerySet, scope: dict) -> QuerySet:
    if scope['mode'] == SCOPE_BRANCH:
        return people.filter(branch__in=scope['branches'])
    if scope['mode'] == SCOPE_EMPLOYEES:
        return people.filter(pk__in=scope['employee_ids'])
    return people


def _branch_counts(people: QuerySet) -> list[dict]:
    rows = people.exclude(branch='').values('branch').annotate(count=Count('pk')).order_by('branch')
    return [{'name': row['branch'], 'count': row['count']} for row in rows]


def _build(cycle, scope: dict) -> tuple[dict, list]:
    """(summary, people who would get a review): who is in scope, who already has one, who would get one, who has no manager."""
    everyone = _active_people()
    chosen = _in_scope(everyone, scope).select_related('reporting_manager', 'reporting_approver')
    joined = chosen.filter(date_of_joining__isnull=False, date_of_joining__lte=cycle.period_end)
    existing = set(PerformanceReview.objects.filter(cycle=cycle, employee__in=joined).values_list('employee_id', flat=True))
    missing = [person for person in joined if person.pk not in existing]
    no_manager = [person for person in missing if resolve_manager(person) is None]
    summary = {
        'cycle_name': cycle.name,
        'in_scope': chosen.count(),
        'not_joined_yet': chosen.count() - joined.count(),
        'already_started': len(existing),
        'to_create': len(missing),
        'without_manager_count': len(no_manager),
        'without_manager': [{'employee_id': p.employee_id, 'name': p.full_name} for p in no_manager[:MAX_LISTED]],
        'branches': _branch_counts(everyone),
    }
    return summary, missing


def plan(cycle, scope: dict) -> dict:
    """What starting would do, without doing it."""
    return _build(cycle, scope)[0]


@transaction.atomic
def start(cycle, scope: dict, *, actor, ip_address: str | None = None) -> dict:
    """Create the missing reviews (manager filled in from the reporting line) and record who did it."""
    result, missing = _build(cycle, scope)
    PerformanceReview.objects.bulk_create(
        [PerformanceReview(employee=person, cycle=cycle, manager=resolve_manager(person)) for person in missing],
        ignore_conflicts=True,         # a review that appeared a moment ago (employee opened it) is left as it is
    )
    AuditLog.objects.create(
        user=actor, action='appraisal_started', module='performance', object_id=str(cycle.pk), ip_address=ip_address,
        changes={'cycle': cycle.name, 'mode': scope['mode'], 'created': len(missing), 'already_started': result['already_started'],
                 'without_manager': result['without_manager_count']},
        branch=getattr(actor, 'branch', '') or '',
    )
    return {**result, 'created': len(missing)}
