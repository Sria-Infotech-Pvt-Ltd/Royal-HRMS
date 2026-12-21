"""Pieces of the appraisal detail: its goals, evidence files, activity history and rating scale."""
from apps.performance.models import Goal

EVENT_LABELS = {
    'added_to_cycle': 'Added to appraisal cycle',
    'goals_assigned': 'Goal assigned',
    'goal_removed': 'Goal removed',
    'self_submitted': 'Self-review submitted',
    'returned_to_employee': 'Returned to employee for correction',
    'manager_submitted': 'Manager review submitted',
    'returned_to_manager': 'Returned to manager by HR',
    'reviewer_assigned': 'Reviewer assigned',
    'calibration_accepted': 'HR calibration: manager rating accepted',
    'calibration_adjusted': 'HR calibration: rating adjusted',
    'approved': 'Appraisal approved',
    'returned_to_hr': 'Returned to HR by approver',
    'increment_approved': 'Increment approved',
    'increment_rejected': 'Increment rejected',
    'promotion_approved': 'Promotion approved',
    'promotion_rejected': 'Promotion rejected',
    'increment_applied': 'Increment applied to salary',
    'published': 'Outcome published',
    'acknowledged': 'Outcome acknowledged',
    'disagreement_raised': 'Acknowledged with disagreement',
    'cancelled': 'Appraisal cancelled',
}
_DEFAULT_POINTS = [{'value': value, 'label': ''} for value in range(1, 6)]


def review_goals(review) -> list:
    return list(Goal.objects.filter(employee_id=review.employee_id, cycle_id=review.cycle_id)
                .order_by('due_date', 'created_at'))


def attachment_rows(review) -> list:
    return [{
        'id': str(item.pk), 'goal': str(item.goal_id) if item.goal_id else None, 'original_name': item.original_name,
        'uploaded_by_name': item.uploaded_by.full_name if item.uploaded_by_id else '', 'created_at': item.created_at,
    } for item in review.attachments.select_related('uploaded_by').order_by('created_at')]


def event_rows(review, legacy: list, *, include_internal: bool) -> list:
    """The activity history, newest first. Reviews from before the activity log keep their derived milestones for the
    steps taken before the first logged event."""
    events = list(review.events.select_related('actor').order_by('created_at'))
    if not include_internal:
        events = [event for event in events if not event.is_internal]
    first_logged = review.events.order_by('created_at').values_list('created_at', flat=True).first()
    rows = [dict(entry, action='') for entry in legacy if first_logged is None or entry['at'] < first_logged]
    rows += [{
        'action': event.action, 'label': EVENT_LABELS.get(event.action, event.action.replace('_', ' ').capitalize()),
        'actor': event.actor.full_name if event.actor_id else 'System', 'at': event.created_at, 'note': event.remarks,
    } for event in events]
    rows.sort(key=lambda row: row['at'], reverse=True)
    return rows


def rating_scale_data(scale, *, with_increments: bool) -> dict:
    """The scale's ratings and categories; the suggested increment ranges are HR guidance, not shown to employees."""
    points = (scale.points if scale is not None else None) or _DEFAULT_POINTS
    keys = ('value', 'label', 'min_score', 'max_score') + (('increment_min', 'increment_max') if with_increments else ())
    return {
        'code': scale.code if scale is not None else '', 'name': scale.name if scale is not None else '',
        'points': [{key: point.get(key) for key in keys if key in point} for point in points],
    }
