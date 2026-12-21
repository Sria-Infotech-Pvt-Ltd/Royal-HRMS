"""What the signed-in user may do to one appraisal right now (their role and the review's stage), and what they may see.

The screens use `allowed_actions` to show only the buttons that will work; the views check the same role rules
(services_appraisal_access) and the services check the stage, so a hidden button is never the only protection.
"""
from apps.performance.models import (
    REVIEW_APPROVED, REVIEW_FINAL_APPROVAL, REVIEW_HR_CALIBRATION, REVIEW_PUBLISHED, REVIEW_SELF_REVIEW,
)
from apps.performance.models_appraisal import DECISION_APPROVED
from apps.performance.services_appraisal_access import (
    can_apply_compensation, can_approve, can_decide_compensation, is_hr, is_reviewer,
)
from apps.performance.services_appraisal_approval import APPLICABLE, DECIDABLE
from apps.performance.services_appraisal_cycle import FINISHED_STATUSES
from apps.performance.services_appraisal_outcome import (
    applied_salary_config_id, increment_recommended, pending_decisions, promotion_recommended,
)
from apps.performance.services_appraisal_workflow import SELF_EDITABLE

ROLE_EMPLOYEE = 'employee'
ROLE_REVIEWER = 'reviewer'
ROLE_HR = 'hr'
ROLE_APPROVER = 'approver'
ROLE_NONE = 'none'


def viewer_role(user, review) -> str:
    """The view the user gets of this review. Their own review is always the employee's view, whatever else they hold."""
    if user.pk == review.employee_id:
        return ROLE_EMPLOYEE
    if is_hr(user, review):
        return ROLE_HR
    if can_approve(user, review) or can_decide_compensation(user, review):
        return ROLE_APPROVER
    if is_reviewer(user, review):
        return ROLE_REVIEWER
    return ROLE_NONE


def _approver_actions(user, review, status: str) -> dict:
    decidable = status in DECIDABLE
    may_decide_pay = can_decide_compensation(user, review)
    return {
        'approve': can_approve(user, review) and status == REVIEW_FINAL_APPROVAL,
        'return_to_hr': can_approve(user, review) and status == REVIEW_FINAL_APPROVAL,
        'decide_increment': may_decide_pay and decidable and increment_recommended(review),
        'decide_promotion': can_approve(user, review) and decidable and promotion_recommended(review),
        'apply_increment': (can_apply_compensation(user, review) and status in APPLICABLE
                            and review.increment_decision == DECISION_APPROVED
                            and not applied_salary_config_id(review)),
    }


def allowed_actions(user, review) -> dict:
    status = review.status
    own = user.pk == review.employee_id
    hr = not own and is_hr(user, review)
    reviewing = not own and (is_reviewer(user, review) or hr)
    actions = {
        'edit_self_review': own and status in SELF_EDITABLE,
        'upload_evidence': own and status in SELF_EDITABLE,
        'acknowledge': own and status == REVIEW_PUBLISHED,
        'assign_goals': reviewing and status in SELF_EDITABLE,
        'manager_review': reviewing and status == REVIEW_SELF_REVIEW,
        'return_to_employee': reviewing and status == REVIEW_SELF_REVIEW,
        'calibrate': hr and status == REVIEW_HR_CALIBRATION,
        'return_to_manager': hr and status == REVIEW_HR_CALIBRATION,
        'assign_reviewer': hr and status in SELF_EDITABLE + (REVIEW_SELF_REVIEW,),
        'publish': hr and status == REVIEW_APPROVED and not pending_decisions(review),
        'cancel': hr and status not in FINISHED_STATUSES,
    }
    if own:
        actions.update({'approve': False, 'return_to_hr': False, 'decide_increment': False,
                        'decide_promotion': False, 'apply_increment': False})
    else:
        actions.update(_approver_actions(user, review, status))
    return actions


def may_see_compensation(user, review) -> bool:
    """CTC figures: HR, approvers and salary managers in scope; never the reviewer (unless they also hold one of those)."""
    if user.pk == review.employee_id:
        return bool(review.published_at) and review.increment_decision == DECISION_APPROVED
    return (is_hr(user, review) or can_approve(user, review) or can_decide_compensation(user, review)
            or can_apply_compensation(user, review))
