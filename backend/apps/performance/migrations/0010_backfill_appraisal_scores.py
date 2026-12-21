"""Fill in the weighted self and manager scores of appraisals submitted before the workflow upgrade.

0008 added self_score and manager_score. The app works them out when the employee submits the self-review and when the
manager saves or submits the manager review, so a review submitted before 0008 has neither. Without manager_score HR
cannot accept the manager rating at calibration ("The manager rating is incomplete, so it cannot be accepted"; the
Save calibration button stays disabled).

Each missing score of a submitted step is recomputed here from the ratings already saved, with the same rule as
services_appraisal_scoring.weighted_score. The rule is copied rather than imported because a migration must not change
behaviour when that module changes later. A score that still cannot be worked out (a rating missing) stays empty, as it
would in the app. Nothing else on the review changes.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import migrations
from django.db.models import Q

_TWO_PLACES = Decimal('0.01')


def _section_weights(template) -> tuple[int, int]:
    """(goals weight, overall-rating weight), in percent; no template means the overall rating alone."""
    if template is None:
        return 0, 100
    weights = {section.get('key'): int(section.get('weight') or 0) for section in template.sections or []}
    return weights.get('goals', 0), weights.get('overall_rating', 0)


def _weighted_score(weights, goals, goal_rating_attr: str, overall_rating: str):
    goals_weight, overall_weight = weights
    overall = Decimal(overall_rating) if overall_rating else None
    if not goals or goals_weight == 0:
        score = overall
    else:
        rated = [(goal.weight_percent or 0, getattr(goal, goal_rating_attr)) for goal in goals]
        total_weight = sum(weight for weight, _ in rated)
        if any(not rating for _, rating in rated) or total_weight <= 0 or (overall_weight and overall is None):
            return None
        goal_part = sum(Decimal(weight) * Decimal(rating) for weight, rating in rated) / Decimal(total_weight)
        parts = Decimal(goals_weight) * goal_part + Decimal(overall_weight) * (overall or 0)
        score = parts / Decimal(goals_weight + overall_weight)
    return score.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP) if score is not None else None


def forwards(apps, schema_editor):
    PerformanceReview = apps.get_model('performance', 'PerformanceReview')
    Goal = apps.get_model('performance', 'Goal')
    ReviewTemplate = apps.get_model('performance', 'ReviewTemplate')
    standard = ReviewTemplate.objects.filter(code='STANDARD_REVIEW').first()

    missing = PerformanceReview.objects.filter(
        Q(self_submitted_at__isnull=False, self_score__isnull=True)
        | Q(manager_submitted_at__isnull=False, manager_score__isnull=True)
    ).select_related('template', 'cycle__template')
    for review in missing.iterator(chunk_size=500):
        weights = _section_weights(review.template or review.cycle.template or standard)
        goals = list(Goal.objects.filter(cycle_id=review.cycle_id, employee_id=review.employee_id))
        changed = []
        if review.self_submitted_at and review.self_score is None:
            review.self_score = _weighted_score(weights, goals, 'self_rating', review.self_rating)
            changed.append('self_score')
        if review.manager_submitted_at and review.manager_score is None:
            review.manager_score = _weighted_score(weights, goals, 'manager_rating', review.manager_rating)
            changed.append('manager_score')
        if any(getattr(review, field) is not None for field in changed):
            review.save(update_fields=changed)


class Migration(migrations.Migration):

    dependencies = [
        ('performance', '0009_appraisal_workflow_existing_data'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
