"""Appraisal steps for the employee, the reviewer and HR. Each function checks the review is at the right stage (so no
stage can be skipped), changes it, and records the step in the activity history; it returns an error message or None.
Who may call each one is checked by the view (services_appraisal_access).
"""
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from apps.performance.models import (
    REVIEW_HR_CALIBRATION, REVIEW_NOT_STARTED, REVIEW_RETURNED, REVIEW_SELF_DRAFT, REVIEW_SELF_REVIEW,
)
from apps.performance.services_appraisal_access import PERM_APPROVE, PERM_COMPENSATION_APPROVE, PERM_HR
from apps.performance.services_appraisal_events import StageError, finish_step, notify, notify_holders, reviewer_of
from apps.performance.services_appraisal_outcome import increment_recommended
from apps.performance.services_appraisal_scoring import (
    MAX_INCREMENT_AMOUNT, MAX_INCREMENT_PERCENT, goal_weight_problem, goals_required, manager_score, positive_decimal,
    rating_problem, scale_for, section_weights, self_score, template_for,
)

SELF_EDITABLE = (REVIEW_NOT_STARTED, REVIEW_SELF_DRAFT, REVIEW_RETURNED)


def _goals(review):
    return list(review.cycle.goals.filter(employee=review.employee).order_by('due_date', 'created_at'))


def _ratings_problem(review, goals, goal_attr: str, overall: str, who: str) -> str | None:
    scale = scale_for(review)
    _, overall_weight = section_weights(template_for(review))
    needs_overall = overall_weight > 0 or not goals
    if any(not getattr(goal, goal_attr) for goal in goals) or (needs_overall and not overall):
        return f'Rate every goal and give {who} overall rating first.'
    for value in [getattr(goal, goal_attr) for goal in goals] + [overall]:
        problem = rating_problem(value, scale)
        if problem:
            return problem
    return None


def mark_draft_saved(review) -> None:
    review.self_draft_saved_at = timezone.now()
    review.recompute_status()
    review.save(update_fields=['self_draft_saved_at', 'status', 'updated_at'])


def submit_self_review(review, actor) -> str | None:
    if review.status not in SELF_EDITABLE:
        return StageError('Your self-review has already been submitted for this cycle.')
    goals = _goals(review)
    if goals_required(review) and not goals:
        return 'No goals have been assigned to you for this cycle yet. Ask your manager or HR to assign them first.'
    problem = goal_weight_problem(goals) or _ratings_problem(review, goals, 'self_rating', review.self_rating, 'your')
    if problem:
        return problem
    from_status = review.status
    review.self_score = self_score(review, goals)
    if review.manager_id is None:
        review.manager = reviewer_of(review)
    review.self_submitted_at = timezone.now()
    finish_step(review, actor, 'self_submitted', from_status)
    reviewer = reviewer_of(review)
    if reviewer:
        notify(reviewer, 'Manager review pending',
               f"{review.employee.full_name}'s self-review for {review.cycle.name} is waiting for your review.",
               review, actor, for_approver=True)
    else:
        notify_holders(PERM_HR, review, 'Appraisal has no reviewer',
                       f'{review.employee.full_name} submitted a self-review but has no reporting manager. Assign a reviewer.',
                       actor)
    return None


def return_to_employee(review, actor, reason: str) -> str | None:
    if review.status != REVIEW_SELF_REVIEW:
        return StageError('Only a submitted self-review that is still with the manager can be returned to the employee.')
    if not reason:
        return 'Enter what the employee should correct.'
    from_status = review.status
    review.self_submitted_at = None
    review.returned_at = timezone.now()
    review.return_reason = reason
    finish_step(review, actor, 'returned_to_employee', from_status, remarks=reason)
    notify(review.employee, 'Appraisal returned for correction',
           f'Your self-review for {review.cycle.name} was returned: {reason}', review, actor)
    return None


def refresh_manager_score(review) -> None:
    review.manager_score = manager_score(review, _goals(review))
    review.save(update_fields=['manager_score', 'updated_at'])


def _recommendation_problem(review) -> str | None:
    if review.recommend_increment and review.proposed_increment_percent is None and review.proposed_increment_amount is None:
        return 'Enter the proposed increment as a percentage or an amount.'
    if review.recommend_promotion and not review.proposed_designation.strip():
        return 'Enter the designation proposed for the promotion.'
    return None


def submit_manager_review(review, actor, *, is_reporting_manager: bool) -> str | None:
    if review.status != REVIEW_SELF_REVIEW:
        return StageError('The manager review can only be submitted after the self-review and before HR calibration.')
    goals = _goals(review)
    problem = (_ratings_problem(review, goals, 'manager_rating', review.manager_rating, 'an')
               or _recommendation_problem(review))
    if problem:
        return problem
    if not (review.manager_notes or '').strip():
        return 'Add your performance feedback before sending to HR.'
    # The development plan and next check-in are required of the reporting manager; HR acting for them may omit them.
    if is_reporting_manager and (not (review.manager_development_plan or '').strip() or not review.manager_next_checkin):
        return 'Add a development plan and the next check-in date before sending to HR.'
    from_status = review.status
    review.manager_score = manager_score(review, goals)
    review.manager_submitted_at = timezone.now()
    finish_step(review, actor, 'manager_submitted', from_status)
    notify_holders(PERM_HR, review, 'HR calibration pending',
                   f"{review.employee.full_name}'s appraisal for {review.cycle.name} is ready for HR calibration.", actor)
    return None


def return_to_manager(review, actor, reason: str) -> str | None:
    if review.status != REVIEW_HR_CALIBRATION:
        return StageError('Only a review waiting for HR calibration can be returned to the manager.')
    if not reason:
        return 'Enter what the manager should correct.'
    from_status = review.status
    review.manager_submitted_at = None
    review.manager_returned_at = timezone.now()
    review.manager_return_reason = reason
    finish_step(review, actor, 'returned_to_manager', from_status, remarks=reason, internal=True)
    notify(reviewer_of(review), 'Appraisal returned for correction',
           f"HR returned {review.employee.full_name}'s appraisal: {reason}", review, actor, for_approver=True)
    return None


def assign_reviewer(review, actor, reviewer) -> str | None:
    if review.status not in SELF_EDITABLE + (REVIEW_SELF_REVIEW,):
        return StageError('A reviewer can only be assigned before the manager review is submitted.')
    if reviewer is None or not reviewer.is_available or reviewer.pk == review.employee_id:
        return 'Choose an active employee other than the person being appraised.'
    from_status = review.status
    review.manager = reviewer
    finish_step(review, actor, 'reviewer_assigned', from_status, remarks=reviewer.full_name, internal=True)
    notify(reviewer, 'Appraisal reviewer assigned',
           f"You are now the reviewer for {review.employee.full_name}'s appraisal ({review.cycle.name}).",
           review, actor, for_approver=True)
    return None


def _apply_calibration_values(review, data) -> str | None:
    if data.get('mode') == 'adjust':
        rating = str(data.get('final_rating') or '').strip()
        problem = rating_problem(rating, scale_for(review)) if rating else 'Choose the adjusted rating.'
        if problem:
            return problem
        if not str(data.get('reason') or '').strip():
            return 'Record the reason for adjusting the manager rating.'
        review.final_rating, review.final_score = rating, Decimal(rating)
        review.calibration_note = str(data['reason']).strip()
    else:
        if review.manager_score is None:
            return 'The manager rating is incomplete, so it cannot be accepted.'
        review.final_score = review.manager_score
        review.final_rating = str(int(review.manager_score.quantize(Decimal('1'), rounding=ROUND_HALF_UP)))
        review.calibration_note = str(data.get('reason') or '').strip()
    percent, problem = positive_decimal(data.get('hr_increment_percent'), 'increment percentage', MAX_INCREMENT_PERCENT)
    amount, amount_problem = positive_decimal(data.get('hr_increment_amount'), 'increment amount', MAX_INCREMENT_AMOUNT)
    if problem or amount_problem:
        return problem or amount_problem
    review.hr_increment_percent, review.hr_increment_amount = percent, amount
    review.hr_recommend_promotion = bool(data.get('hr_recommend_promotion'))
    review.hr_proposed_designation = str(data.get('hr_proposed_designation') or '').strip()[:100]
    review.hr_training_recommendation = str(data.get('hr_training_recommendation') or '').strip()
    review.hr_internal_remarks = str(data.get('hr_internal_remarks') or '').strip()
    if review.hr_recommend_promotion and not review.hr_proposed_designation:
        return 'Enter the designation HR recommends for the promotion.'
    return None


def calibrate_and_forward(review, actor, data) -> str | None:
    """HR accepts or adjusts the manager rating, adds HR recommendations, and forwards the appraisal for final approval
    (or, when the cycle's policy needs no approval, marks it ready to publish)."""
    if review.status != REVIEW_HR_CALIBRATION:
        return StageError('This review is not waiting for HR calibration.')
    problem = _apply_calibration_values(review, data)
    if problem:
        return problem
    from_status = review.status
    now = timezone.now()
    review.hr_calibrated_at, review.calibrated_by = now, actor
    needs_approval = review.cycle.requires_final_approval
    if not needs_approval:
        review.approved_at = now
    action = 'calibration_adjusted' if data.get('mode') == 'adjust' else 'calibration_accepted'
    finish_step(review, actor, action, from_status, remarks=review.calibration_note, internal=True)
    name = review.employee.full_name
    if needs_approval:
        notify_holders(PERM_APPROVE, review, 'Appraisal approval pending',
                       f"{name}'s appraisal for {review.cycle.name} is waiting for final approval.", actor)
    if increment_recommended(review):
        notify_holders(PERM_COMPENSATION_APPROVE, review, 'Increment approval pending',
                       f"An increment is recommended for {name} ({review.cycle.name}).", actor)
    return None
