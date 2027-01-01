"""The HR appraisal dashboard: which reviews a user may see, the filters, overdue stages and the real counts behind the
Overview cards. Every count is taken from the same filtered set of reviews as the Review Queue, so a card and the list
it opens always agree.
"""
from django.db.models import Count, F, Q
from django.utils import timezone

from core.access import employees_in_scope

from apps.performance.models import (
    CYCLE_ACTIVE, GOAL_AT_RISK, REVIEW_ACKNOWLEDGED, REVIEW_APPROVED, REVIEW_CANCELLED, REVIEW_COMPLETED,
    REVIEW_FINAL_APPROVAL, REVIEW_HR_CALIBRATION, REVIEW_NOT_STARTED, REVIEW_PUBLISHED, REVIEW_RETURNED,
    REVIEW_SELF_DRAFT, REVIEW_SELF_REVIEW, Goal, PerformanceReview, ReviewCycle,
)

SELF_STAGES = (REVIEW_NOT_STARTED, REVIEW_SELF_DRAFT, REVIEW_RETURNED)
AFTER_SELF = (REVIEW_SELF_REVIEW, REVIEW_HR_CALIBRATION, REVIEW_FINAL_APPROVAL, REVIEW_APPROVED, REVIEW_PUBLISHED,
              REVIEW_ACKNOWLEDGED, REVIEW_COMPLETED)
AFTER_MANAGER = AFTER_SELF[1:]
DONE = (REVIEW_ACKNOWLEDGED, REVIEW_COMPLETED)
# The card keys the Overview shows; each is also a `card` filter on the queue.
CARD_FILTERS = {
    'eligible': Q(),
    'self_submitted': Q(status__in=AFTER_SELF),
    'manager_completed': Q(status__in=AFTER_MANAGER),
    'manager_pending': Q(status=REVIEW_SELF_REVIEW),
    'hr_pending': Q(status=REVIEW_HR_CALIBRATION),
    'approval_pending': Q(status=REVIEW_FINAL_APPROVAL),
    'ready_to_publish': Q(status=REVIEW_APPROVED),
    'published': Q(published_at__isnull=False),
    'acknowledged': Q(status__in=DONE),
    'disagreements': Q(disagreement_raised_at__isnull=False),
    'without_reviewer': Q(manager__isnull=True, employee__reporting_manager__isnull=True, employee__dotted_line_manager__isnull=True,
                          status__in=SELF_STAGES + (REVIEW_SELF_REVIEW,)),
}


def overdue_q(today) -> Q:
    """Reviews still in a stage whose deadline has passed (stages without a deadline are never overdue)."""
    return (Q(status__in=SELF_STAGES, cycle__self_review_due__lt=today)
            | Q(status=REVIEW_SELF_REVIEW, cycle__manager_review_due__lt=today)
            | Q(status=REVIEW_HR_CALIBRATION, cycle__hr_calibration_due__lt=today)
            | Q(status__in=(REVIEW_FINAL_APPROVAL, REVIEW_APPROVED), cycle__publication_date__lt=today))


def is_overdue(review, today=None) -> bool:
    today = today or timezone.localdate()
    cycle = review.cycle
    due = {
        REVIEW_SELF_REVIEW: cycle.manager_review_due, REVIEW_HR_CALIBRATION: cycle.hr_calibration_due,
        REVIEW_FINAL_APPROVAL: cycle.publication_date, REVIEW_APPROVED: cycle.publication_date,
    }.get(review.status, cycle.self_review_due if review.status in SELF_STAGES else None)
    return bool(due and due < today)


def reviews_in_scope(user):
    """Reviews of employees the user may manage (all of them for full access)."""
    from apps.accounts.models import User

    people = User.objects.filter(employees_in_scope(user)).values('pk')
    return PerformanceReview.objects.filter(employee__in=people)


def selected_cycles(params):
    """The cycle chosen in the filter, else every active cycle."""
    cycle_id = params.get('cycle')
    if cycle_id:
        return ReviewCycle.objects.filter(pk=cycle_id)
    return ReviewCycle.objects.filter(status=CYCLE_ACTIVE)


def _people_filter(params) -> Q:
    condition = Q()
    if params.get('branch'):
        condition &= Q(employee__branch_fk_id=params['branch'])
    if params.get('department'):
        condition &= Q(employee__department=params['department'])
    if params.get('employee_type'):
        condition &= Q(employee__employee_type=params['employee_type'])
    search = (params.get('search') or '').strip()
    if search:
        condition &= Q(employee__full_name__icontains=search) | Q(employee__employee_id__icontains=search)
    return condition


def filtered_reviews(user, params, *, with_card: bool = True):
    """The reviews behind the dashboard and the queue: in the user's scope, the chosen cycles and the people filters;
    with_card also applies the stage / card / overdue / goals-at-risk choices of the queue."""
    cycles = selected_cycles(params)
    reviews = reviews_in_scope(user).filter(cycle__in=cycles).filter(_people_filter(params))
    if params.get('status') != REVIEW_CANCELLED and params.get('card') != 'cancelled':
        reviews = reviews.exclude(status=REVIEW_CANCELLED)
    if not with_card:
        return reviews
    if params.get('status'):
        reviews = reviews.filter(status=params['status'])
    card = params.get('card')
    if card == 'overdue':
        reviews = reviews.filter(overdue_q(timezone.localdate()))
    elif card == 'goals_at_risk':
        reviews = reviews.filter(employee__goals__status=GOAL_AT_RISK, employee__goals__cycle=F('cycle')).distinct()
    elif card == 'cancelled':
        reviews = reviews.filter(status=REVIEW_CANCELLED)
    elif card in CARD_FILTERS:
        reviews = reviews.filter(CARD_FILTERS[card])
    return reviews


def stats(user, params) -> dict:
    """Counts for the Overview cards, over the same reviews as the queue (without the queue's stage choice)."""
    reviews = filtered_reviews(user, params, with_card=False)
    today = timezone.localdate()
    aggregates = {key: Count('pk', filter=condition) for key, condition in CARD_FILTERS.items()}
    aggregates['overdue'] = Count('pk', filter=overdue_q(today))
    counts = reviews.aggregate(**aggregates)
    goals = Goal.objects.filter(cycle__in=selected_cycles(params), status=GOAL_AT_RISK,
                                employee__in=reviews.values('employee'))
    counts['goals_at_risk'] = goals.count()
    counts['active_cycles'] = ReviewCycle.objects.filter(status=CYCLE_ACTIVE).count()
    grouped = reviews.order_by().values('status').annotate(total=Count('pk'))
    counts['by_status'] = {row['status']: row['total'] for row in grouped}
    return counts


def filter_options(user, params) -> dict:
    """Departments and employee types present among the reviews the user can see, for the filter drop-downs."""
    reviews = reviews_in_scope(user).filter(cycle__in=selected_cycles(params)).order_by()
    departments = reviews.exclude(employee__department='').values_list('employee__department', flat=True).distinct()
    types = reviews.exclude(employee__employee_type='').values_list('employee__employee_type', flat=True).distinct()
    return {'departments': sorted(set(departments)), 'employee_types': sorted(set(types))}


def previous_appraisals(review, limit: int = 5) -> list:
    """The employee's earlier appraisals that reached publication, newest first, for HR calibration."""
    earlier = (PerformanceReview.objects.filter(employee_id=review.employee_id, published_at__isnull=False)
               .exclude(pk=review.pk).select_related('cycle').order_by('-cycle__period_start')[:limit])
    return [{
        'cycle_name': item.cycle.name, 'period_end': item.cycle.period_end, 'final_rating': item.final_rating,
        'final_score': item.final_score, 'approved_increment_percent': item.approved_increment_percent,
        'approved_designation': item.approved_designation,
    } for item in earlier]
