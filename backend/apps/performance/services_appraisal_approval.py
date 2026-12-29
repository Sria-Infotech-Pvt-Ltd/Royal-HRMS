"""Final approval, the separate increment and promotion decisions, publication, the employee's acknowledgement, and
cancellation. Same rules as services_appraisal_workflow: each function checks the review is at the right stage, records
the step in the activity history, and returns an error message or None. Who may call each one is checked by the view
(services_appraisal_access): the appraisal is approved by an `employees.approve` holder, the increment by a
`payroll.committee_approve` holder, and both must be a second person.
"""

from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.performance.models import (
    REVIEW_ACKNOWLEDGED, REVIEW_APPROVED, REVIEW_COMPLETED, REVIEW_FINAL_APPROVAL, REVIEW_PUBLISHED,
)
from apps.performance.models_appraisal import DECISION_APPROVED, DECISION_REJECTED
from apps.performance.services_appraisal_access import PERM_COMPENSATION_APPLY, PERM_HR
from apps.performance.services_appraisal_cycle import FINISHED_STATUSES
from apps.performance.services_appraisal_events import (
    StageError, finish_step, notify, notify_holders, record_event, reviewer_of,
)
from apps.performance.services_appraisal_scoring import (
    MAX_INCREMENT_AMOUNT, MAX_INCREMENT_PERCENT, positive_decimal,
)
from apps.performance.services_appraisal_outcome import (
    applied_salary_config_id, apply_increment, increment_recommended, pending_decisions, promotion_recommended,
    recommended_designation, recommended_increment,
)

DECIDABLE = (REVIEW_FINAL_APPROVAL, REVIEW_APPROVED)
APPLICABLE = (REVIEW_APPROVED, REVIEW_PUBLISHED, REVIEW_ACKNOWLEDGED, REVIEW_COMPLETED)
MAX_REMARKS = 2000


def _text(value) -> str:
    return str(value or '').strip()[:MAX_REMARKS]


def _is_true(value) -> bool:
    return value in (True, 1, '1', 'true', 'True')


def _tell_hr_if_ready(review, actor) -> None:
    if review.status == REVIEW_APPROVED and not pending_decisions(review):
        notify_holders(PERM_HR, review, 'Appraisal ready to publish',
                       f"{review.employee.full_name}'s appraisal for {review.cycle.name} is approved and ready to "
                       'publish.', actor)


def _clear_decisions(review) -> None:
    review.increment_decision = review.promotion_decision = review.approved_designation = ''
    review.approved_increment_percent = review.approved_increment_amount = review.increment_effective_date = None
    review.increment_decided_by = review.promotion_decided_by = None
    review.increment_decided_at = review.promotion_decided_at = None


def approve(review, actor, remarks: str) -> str | None:
    if review.status != REVIEW_FINAL_APPROVAL:
        return StageError('This appraisal is not waiting for final approval.')
    from_status = review.status
    review.approved_at, review.approved_by, review.approval_remarks = timezone.now(), actor, _text(remarks)
    finish_step(review, actor, 'approved', from_status, remarks=review.approval_remarks, internal=True)
    _tell_hr_if_ready(review, actor)
    return None


def return_to_hr(review, actor, reason: str) -> str | None:
    """Send a calibrated appraisal back to HR. Decisions taken on its recommendations are cleared, since HR may change
    them."""
    if review.status != REVIEW_FINAL_APPROVAL:
        return StageError('Only an appraisal waiting for final approval can be returned to HR.')
    reason = _text(reason)
    if not reason:
        return 'Enter what HR should correct.'
    from_status = review.status
    review.hr_calibrated_at = None
    _clear_decisions(review)
    finish_step(review, actor, 'returned_to_hr', from_status, remarks=reason, internal=True)
    message = f"{review.employee.full_name}'s appraisal for {review.cycle.name} was returned for correction: {reason}"
    if review.calibrated_by_id:
        notify(review.calibrated_by, 'Appraisal returned to HR', message, review, actor, for_approver=True)
    else:
        notify_holders(PERM_HR, review, 'Appraisal returned to HR', message, actor)
    return None


def _approved_increment_values(review, data) -> str | None:
    """Take the approved percentage or amount (the recommendation when none is given) and the effective date."""
    percent, problem = positive_decimal(data.get('percent'), 'percentage', MAX_INCREMENT_PERCENT)
    amount, amount_problem = positive_decimal(data.get('amount'), 'amount', MAX_INCREMENT_AMOUNT)
    if problem or amount_problem:
        return problem or amount_problem
    if percent is not None and amount is not None:
        return 'Enter the approved increment as a percentage or an amount, not both.'
    if percent is None and amount is None:
        percent, amount = recommended_increment(review)
        if percent is not None:
            amount = None
    effective = parse_date(str(data.get('effective_date') or ''))
    if effective is None:
        return 'Choose the date the increment takes effect.'
    if effective < review.cycle.period_start:
        return 'The increment cannot take effect before the appraisal period starts.'
    review.approved_increment_percent, review.approved_increment_amount = percent, amount
    review.increment_effective_date = effective
    return None


def decide_increment(review, actor, data) -> str | None:
    if review.status not in DECIDABLE:
        return StageError('An increment can be decided only after HR calibration and before the appraisal is published.')
    if not increment_recommended(review):
        return 'No increment was recommended for this appraisal.'
    if applied_salary_config_id(review):
        return StageError('This increment has already been applied to the salary and can no longer be changed.')
    decision, remarks = data.get('decision'), _text(data.get('remarks'))
    if decision == DECISION_APPROVED:
        problem = _approved_increment_values(review, data)
        if problem:
            return problem
    elif decision == DECISION_REJECTED:
        if not remarks:
            return 'Enter the reason for rejecting the increment.'
        review.approved_increment_percent = review.approved_increment_amount = review.increment_effective_date = None
    else:
        return 'Choose whether to approve or reject the increment.'
    from_status = review.status
    review.increment_decision, review.increment_decided_by = decision, actor
    review.increment_decided_at = timezone.now()
    finish_step(review, actor, f'increment_{decision}', from_status, remarks=remarks, internal=True)
    if decision == DECISION_APPROVED:
        notify_holders(PERM_COMPENSATION_APPLY, review, 'Approved increment to apply',
                       f"An increment for {review.employee.full_name} ({review.cycle.name}) is approved. Apply it "
                       'from the appraisal once the appraisal is approved.', actor)
    _tell_hr_if_ready(review, actor)
    return None


def decide_promotion(review, actor, data) -> str | None:
    if review.status not in DECIDABLE:
        return StageError('A promotion can be decided only after HR calibration and before the appraisal is published.')
    if not promotion_recommended(review):
        return 'No promotion was recommended for this appraisal.'
    decision, remarks = data.get('decision'), _text(data.get('remarks'))
    if decision == DECISION_APPROVED:
        designation = _text(data.get('designation'))[:100] or recommended_designation(review)
        if not designation:
            return 'Enter the designation approved for the promotion.'
        review.approved_designation = designation
    elif decision == DECISION_REJECTED:
        if not remarks:
            return 'Enter the reason for rejecting the promotion.'
        review.approved_designation = ''
    else:
        return 'Choose whether to approve or reject the promotion.'
    from_status = review.status
    review.promotion_decision, review.promotion_decided_by = decision, actor
    review.promotion_decided_at = timezone.now()
    finish_step(review, actor, f'promotion_{decision}', from_status, remarks=remarks, internal=True)
    if decision == DECISION_APPROVED:
        notify_holders(PERM_HR, review, 'Approved promotion to record',
                       f"A promotion to {review.approved_designation} is approved for {review.employee.full_name}. "
                       "The reporting manager can now raise it with Change Position on the employee's record.", actor)
    _tell_hr_if_ready(review, actor)
    return None


def publish(review, actor) -> str | None:
    if review.status != REVIEW_APPROVED:
        return StageError('Only an approved appraisal can be published.')
    pending = pending_decisions(review)
    if pending:
        return StageError(f"Decide the {' and '.join(pending)} recommendation before publishing.")
    from_status = review.status
    review.published_at, review.published_by = timezone.now(), actor
    finish_step(review, actor, 'published', from_status)
    notify(review.employee, 'Your appraisal is published',
           f'Your appraisal for {review.cycle.name} is published. Open it to read the outcome and acknowledge it.',
           review, actor)
    return None


def acknowledge(review, actor, data) -> str | None:
    """The employee confirms they have read the outcome, optionally raising a disagreement where the cycle allows it."""
    if review.status != REVIEW_PUBLISHED:
        return StageError('Only a published appraisal that is not yet acknowledged can be acknowledged.')
    disagree = _is_true(data.get('disagree'))
    if disagree:
        if not review.cycle.allow_disagreement:
            return 'This appraisal cycle does not accept disagreements.'
        remarks = _text(data.get('disagreement_remarks'))
        if not remarks:
            return 'Explain what you disagree with.'
        review.disagreement_raised_at, review.disagreement_remarks = timezone.now(), remarks
    from_status = review.status
    review.acknowledged_at = timezone.now()
    review.acknowledgement_comment = _text(data.get('comment'))
    action = 'disagreement_raised' if disagree else 'acknowledged'
    finish_step(review, actor, action, from_status, remarks=review.disagreement_remarks if disagree else '')
    title = 'Appraisal disagreement raised' if disagree else 'Appraisal acknowledged'
    message = (f'{review.employee.full_name} acknowledged the appraisal for {review.cycle.name}'
               + (' and raised a disagreement.' if disagree else '.'))
    notify_holders(PERM_HR, review, title, message, actor)
    notify(reviewer_of(review), title, message, review, actor, for_approver=True)
    return None


def cancel(review, actor, reason: str) -> str | None:
    if review.status in FINISHED_STATUSES:
        return StageError('A published, completed or cancelled appraisal cannot be cancelled.')
    reason = _text(reason)
    if not reason:
        return 'Enter the reason for cancelling this appraisal.'
    if applied_salary_config_id(review):
        return StageError('The increment has already been applied to the salary, so this appraisal cannot be cancelled.')
    from_status = review.status
    review.cancelled_at, review.cancel_reason = timezone.now(), reason
    finish_step(review, actor, 'cancelled', from_status, remarks=reason, internal=True)
    message = f'The appraisal for {review.cycle.name} was cancelled by HR.'
    notify(review.employee, 'Appraisal cancelled', message, review, actor)
    notify(reviewer_of(review), 'Appraisal cancelled', f'{review.employee.full_name}: {message}', review, actor,
           for_approver=True)
    return None


def apply_approved_increment(review, actor) -> str | None:
    """Save the approved increment as a new effective-dated salary record (only once the appraisal is approved)."""
    if review.status not in APPLICABLE:
        return StageError('The increment can be applied only after the appraisal is approved.')
    problem = apply_increment(review, actor)
    if problem:
        return problem
    record_event(review, 'increment_applied', actor, from_status=review.status, internal=True)
    return None
