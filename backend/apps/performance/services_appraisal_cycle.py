"""Who is in an appraisal cycle, the preview HR sees before launching it, and the launch itself.

Eligible: active employees with an employee code, joined on or before the period end (and at least the cycle's minimum
service days before it), matching the cycle's branch / department / employee-type choices, limited to the selected
employees when any are chosen, and, for a probation cycle, not yet confirmed. Accounts excluded from headcount (system
and service users) never are. An employee already in an unfinished appraisal of another active cycle is left out and
listed as a conflict, so nobody has two open appraisals. Launching creates exactly one review per eligible employee
(running it again only adds people who have become eligible since).
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.employee_order import employee_id_order
from core.access import excluded_from_headcount

from apps.performance.models import (
    CYCLE_ACTIVE, CYCLE_CLOSED, REVIEW_ACKNOWLEDGED, REVIEW_CANCELLED, REVIEW_COMPLETED, REVIEW_PUBLISHED,
    PerformanceReview, ReviewCycle, ReviewEvent, ReviewTemplate,
)
from apps.performance.services_appraisal_events import NOTIFICATION_MODULE, NOTIFICATION_TYPE

FINISHED_STATUSES = (REVIEW_PUBLISHED, REVIEW_ACKNOWLEDGED, REVIEW_COMPLETED, REVIEW_CANCELLED)
PREVIEW_LIMIT = 500


def _candidates(cycle):
    from apps.accounts.models import User

    people = (User.objects.filter(is_active=True, login_disabled=False, date_of_joining__isnull=False, date_of_joining__lte=cycle.period_end)
              .exclude(employee_id='').exclude(excluded_from_headcount()))
    if cycle.min_service_days:
        people = people.filter(date_of_joining__lte=cycle.period_end - timedelta(days=cycle.min_service_days))
    if cycle.cycle_type == 'probation':
        people = people.filter(confirmation_date__isnull=True)
    if cycle.pk:
        branch_ids = list(cycle.branches.values_list('pk', flat=True))
        selected_ids = list(cycle.selected_employees.values_list('pk', flat=True))
        if branch_ids:
            people = people.filter(branch_fk_id__in=branch_ids)
        if selected_ids:
            people = people.filter(pk__in=selected_ids)
    if cycle.departments:
        people = people.filter(department__in=cycle.departments)
    if cycle.employee_types:
        people = people.filter(employee_type__in=cycle.employee_types)
    return people.select_related('reporting_manager', 'dotted_line_manager', 'reporting_approver').order_by(*employee_id_order())


def _busy_elsewhere(cycle) -> dict:
    """employee id -> name of the other active cycle in which they have an unfinished appraisal."""
    open_reviews = (PerformanceReview.objects.filter(cycle__status=CYCLE_ACTIVE).exclude(cycle=cycle)
                    .exclude(status__in=FINISHED_STATUSES).values_list('employee_id', 'cycle__name'))
    return dict(open_reviews)


def eligible_employees(cycle) -> tuple[list, list]:
    """(eligible employees, [(employee, other cycle name)] left out because of an open appraisal elsewhere)."""
    busy = _busy_elsewhere(cycle)
    eligible, conflicts = [], []
    for person in _candidates(cycle):
        (conflicts.append((person, busy[person.pk])) if person.pk in busy else eligible.append(person))
    return eligible, conflicts


def _specificity(template, employee) -> int | None:
    """How many of the template's applicability rules the employee matches; None if any rule excludes them."""
    score = 0
    for rule, value in ((template.departments, employee.department), (template.designations, employee.designation),
                        (template.employee_types, employee.employee_type)):
        if rule:
            if value not in rule:
                return None
            score += 1
    return score


def resolve_template(employee, cycle, templates=None):
    """The most specific active template meant for this employee's department / designation / type, else the
    cycle's own template."""
    templates = templates if templates is not None else list(ReviewTemplate.objects.filter(is_active=True))
    best, best_score = None, 0
    for template in templates:
        score = _specificity(template, employee)
        if score and score > best_score:
            best, best_score = template, score
    return best or cycle.template


def preview(cycle) -> dict:
    from apps.performance.views._shared import _resolve_manager

    eligible, conflicts = eligible_employees(cycle)
    templates = list(ReviewTemplate.objects.filter(is_active=True))
    already = set(PerformanceReview.objects.filter(cycle=cycle).values_list('employee_id', flat=True)) if cycle.pk else set()
    rows = []
    for person in eligible[:PREVIEW_LIMIT]:
        manager = _resolve_manager(person)
        template = resolve_template(person, cycle, templates)
        rows.append({
            'id': str(person.pk), 'name': person.full_name, 'employee_code': person.employee_id,
            'department': person.department, 'designation': person.designation, 'employee_type': person.employee_type,
            'reviewer': manager.full_name if manager else '', 'template': template.name if template else '',
            'already_in_cycle': person.pk in already,
        })
    return {
        'eligible_count': len(eligible),
        'without_reviewer_count': sum(1 for person in eligible if _resolve_manager(person) is None),
        'already_in_cycle_count': sum(1 for person in eligible if person.pk in already),
        'employees': rows,
        'truncated': len(eligible) > PREVIEW_LIMIT,
        'conflicts': [{'name': person.full_name, 'employee_code': person.employee_id, 'cycle': name}
                      for person, name in conflicts],
    }


@transaction.atomic
def launch(cycle, actor, *, should_notify: bool = True) -> list:
    """Create the missing reviews for every eligible employee. Returns the new reviews (one per employee per cycle)."""
    from apps.performance.views._shared import _resolve_manager

    # Lock the cycle so two launches at once cannot both add the same people.
    type(cycle).objects.select_for_update().filter(pk=cycle.pk).first()
    eligible, _ = eligible_employees(cycle)
    existing = set(PerformanceReview.objects.filter(cycle=cycle).values_list('employee_id', flat=True))
    templates = list(ReviewTemplate.objects.filter(is_active=True))
    created = [
        PerformanceReview(employee=person, cycle=cycle, manager=_resolve_manager(person),
                          template=resolve_template(person, cycle, templates))
        for person in eligible if person.pk not in existing
    ]
    PerformanceReview.objects.bulk_create(created)
    actor_ref = actor if getattr(actor, 'pk', None) else None
    ReviewEvent.objects.bulk_create([
        ReviewEvent(review=review, action='added_to_cycle', actor=actor_ref, to_status=review.status) for review in created
    ])
    if not cycle.launched_at:
        cycle.launched_at = timezone.now()
        cycle.save(update_fields=['launched_at', 'updated_at'])
    if should_notify:
        transaction.on_commit(lambda: _notify_started(created, cycle, actor_ref))
    return created


def _notify_started(reviews, cycle, actor) -> None:
    from apps.notifications.models import Notification

    notifications = [
        Notification(user_id=review.employee_id, title='Appraisal cycle started',
                     message=f'{cycle.name} has started. Your self-review is due by {cycle.self_review_due:%d %b %Y}.',
                     notification_type=NOTIFICATION_TYPE, module=NOTIFICATION_MODULE, reference_id=str(review.pk),
                     created_by=actor)
        for review in reviews
    ]
    Notification.objects.bulk_create(notifications)
    from apps.notifications.signals import queue_phone_pushes
    queue_phone_pushes(notifications)   # bulk_create sends no post_save


def ensure_launched(cycle) -> None:
    """A cycle activated before launching existed gets its missing reviews on first use, without "cycle started"
    notifications (it started long before)."""
    if cycle.status == CYCLE_ACTIVE and not cycle.launched_at:
        launch(cycle, None, should_notify=False)


def current_review_for(employee):
    """The appraisal the employee should see now: an unfinished one in an active cycle, else a published one still to
    acknowledge, else their latest one in an active cycle. Cycles activated before launching existed are launched here."""
    for cycle in ReviewCycle.objects.filter(status=CYCLE_ACTIVE, launched_at__isnull=True):
        ensure_launched(cycle)
    reviews = (PerformanceReview.objects.filter(employee=employee).exclude(status=REVIEW_CANCELLED)
               .select_related('cycle').order_by('-cycle__period_start'))
    return (reviews.filter(cycle__status=CYCLE_ACTIVE).exclude(status__in=FINISHED_STATUSES).first()
            or reviews.filter(status=REVIEW_PUBLISHED).first()
            or reviews.filter(cycle__status=CYCLE_ACTIVE).first())


def close_cycle(cycle) -> int:
    """Close the cycle; acknowledged appraisals in it become Completed. Returns how many were completed."""
    cycle.status = CYCLE_CLOSED
    cycle.save(update_fields=['status', 'updated_at'])
    return PerformanceReview.objects.filter(cycle=cycle, status=REVIEW_ACKNOWLEDGED).update(status=REVIEW_COMPLETED)


def ready_to_close(cycle, today) -> bool:
    """Every deadline has passed and no appraisal in the cycle is still open (open ones stay visible as overdue)."""
    deadlines = [day for day in (cycle.period_end, cycle.manager_review_due, cycle.hr_calibration_due,
                                 cycle.publication_date) if day]
    if max(deadlines) >= today:
        return False
    return not PerformanceReview.objects.filter(cycle=cycle).exclude(status__in=FINISHED_STATUSES).exists()
