"""Ratings, weighted scores and performance categories: one calculation, used by every appraisal screen.

The template decides the weights: its "goals" section (KRA/KPI goals, each with a weightage that must total 100%) and its
"overall_rating" section (the overall rating). Sections must total 100%. With no goals assigned, a qualitative appraisal
(where the cycle's policy allows one) is scored on the overall rating alone. The rating scale's points decide the allowed
ratings, the category labels, the score range of each category and any suggested increment range; nothing here is a
built-in percentage.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from apps.performance.models import RatingScale, ReviewTemplate

STANDARD_TEMPLATE_CODE = 'STANDARD_REVIEW'
STANDARD_SCALE_CODE = 'STANDARD_1_5'
GOALS_SECTION = 'goals'
OVERALL_SECTION = 'overall_rating'
_TWO_PLACES = Decimal('0.01')
MAX_INCREMENT_PERCENT = Decimal('100')
MAX_INCREMENT_AMOUNT = Decimal('9999999999.99')


def positive_decimal(value, label: str, high: Decimal) -> tuple[Decimal | None, str | None]:
    """A typed increment figure: blank gives (None, None); anything else must be a number above 0 and at most `high`."""
    if value in (None, ''):
        return None, None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None, f'Enter the {label} as a number.'
    if not number.is_finite() or number <= 0 or number > high:
        return None, f'Enter a {label} greater than 0 and at most {high}.'
    return number.quantize(_TWO_PLACES), None


def template_for(review) -> ReviewTemplate | None:
    return review.template or review.cycle.template or ReviewTemplate.objects.filter(code=STANDARD_TEMPLATE_CODE).first()


def scale_for(review) -> RatingScale | None:
    template = template_for(review)
    if template is not None:
        return template.rating_scale
    return RatingScale.objects.filter(code=STANDARD_SCALE_CODE).first()


def rating_values(scale) -> list[str]:
    """Allowed ratings, lowest first. The rating fields hold one digit, so the scale's points are 1 to 9 at most."""
    points = (scale.points if scale is not None else None) or [{'value': n} for n in range(1, 6)]
    return sorted({str(point['value']) for point in points}, key=int)


def rating_problem(value, scale) -> str | None:
    if value in ('', None):
        return None
    allowed = rating_values(scale)
    if str(value) not in allowed:
        return f'Choose a rating from {allowed[0]} to {allowed[-1]}.'
    return None


def section_weights(template) -> tuple[int, int]:
    """(goals weight, overall-rating weight), in percent."""
    if template is None:
        return 0, 100
    weights = {section.get('key'): int(section.get('weight') or 0) for section in template.sections or []}
    return weights.get(GOALS_SECTION, 0), weights.get(OVERALL_SECTION, 0)


def sections_problem(sections) -> str | None:
    total = sum(int(section.get('weight') or 0) for section in sections or [])
    return None if total == 100 else f'Section weightages total {total}%; they must total 100%.'


def goals_required(review) -> bool:
    """A goal-based template needs assigned goals unless the cycle's policy allows a qualitative appraisal."""
    template = template_for(review)
    goals_weight, _ = section_weights(template)
    is_goal_based = template is not None and template.requires_goals and goals_weight > 0
    return is_goal_based and not review.cycle.allow_qualitative_review


def goal_weight_problem(goals) -> str | None:
    if not goals:
        return None
    if any(goal.weight_percent in (None, 0) for goal in goals):
        return 'Every goal needs a weightage.'
    total = sum(goal.weight_percent for goal in goals)
    return None if total == 100 else f'Goal weightages total {total}%; they must total 100%.'


def _goal_part(goals, rating_attr) -> Decimal | None:
    rated = [(goal.weight_percent or 0, getattr(goal, rating_attr)) for goal in goals]
    if not rated or any(not rating for _, rating in rated):
        return None
    total_weight = sum(weight for weight, _ in rated)
    if total_weight <= 0:
        return None
    return sum(Decimal(weight) * Decimal(rating) for weight, rating in rated) / Decimal(total_weight)


def weighted_score(review, goals, *, goal_rating_attr: str, overall_rating: str) -> Decimal | None:
    """The weighted rating for one party (employee or manager). None until every part it needs has a rating."""
    goals_weight, overall_weight = section_weights(template_for(review))
    overall = Decimal(overall_rating) if overall_rating else None
    if not goals or goals_weight == 0:
        score = overall
    else:
        goal_part = _goal_part(goals, goal_rating_attr)
        if goal_part is None or (overall_weight and overall is None):
            return None
        parts = Decimal(goals_weight) * goal_part + Decimal(overall_weight) * (overall or 0)
        score = parts / Decimal(goals_weight + overall_weight)
    return score.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP) if score is not None else None


def self_score(review, goals) -> Decimal | None:
    return weighted_score(review, goals, goal_rating_attr='self_rating', overall_rating=review.self_rating)


def manager_score(review, goals) -> Decimal | None:
    return weighted_score(review, goals, goal_rating_attr='manager_rating', overall_rating=review.manager_rating)


def category_for(score, scale) -> dict | None:
    """The scale point whose score range holds `score` (or, when the scale sets no ranges, the nearest point), with
    its label and any suggested increment range configured for it."""
    if score is None or scale is None or not scale.points:
        return None
    score = Decimal(str(score))
    points = scale.points
    if all('min_score' in point and 'max_score' in point for point in points):
        match = next((point for point in points
                      if Decimal(str(point['min_score'])) <= score <= Decimal(str(point['max_score']))), None)
    else:
        nearest = int(score.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        match = next((point for point in points if int(point['value']) == nearest), None)
    if match is None:
        return None
    return {
        'value': match['value'], 'label': match.get('label', ''),
        'increment_min': match.get('increment_min'), 'increment_max': match.get('increment_max'),
    }


def points_problem(points) -> str | None:
    """Validate a rating scale's points as HR configures them."""
    if not isinstance(points, list) or not points:
        return 'Add at least one rating.'
    values = []
    for point in points:
        value = point.get('value') if isinstance(point, dict) else None
        if not isinstance(value, int) or not 1 <= value <= 9:
            return 'Each rating value must be a whole number from 1 to 9.'
        if not str(point.get('label') or '').strip():
            return 'Each rating needs a category name.'
        low, high = point.get('min_score'), point.get('max_score')
        if (low is None) != (high is None) or (low is not None and float(low) > float(high)):
            return f'Rating {value}: set both ends of the score range, lowest first.'
        inc_low, inc_high = point.get('increment_min'), point.get('increment_max')
        if inc_low is not None and inc_high is not None and float(inc_low) > float(inc_high):
            return f'Rating {value}: the suggested increment range must run from lowest to highest.'
        values.append(value)
    if len(set(values)) != len(values):
        return 'Each rating value can appear only once.'
    return None
