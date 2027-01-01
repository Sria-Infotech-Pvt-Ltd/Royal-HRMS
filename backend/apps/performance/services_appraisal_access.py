"""Who may do what to an appraisal. Every rule is checked on the server, per review.

No new permission codenames: the signed-in user's permissions travel in the auth cookie, which is already close to the
browser's 4 KB limit, so the appraisal roles reuse existing permissions:

| Appraisal action                                             | Needs                                             |
|--------------------------------------------------------------|---------------------------------------------------|
| Manage cycles and templates, assign goals, calibrate,        | performance.manage_cycles, and the employee in    |
| publish, assign a reviewer, view reports                     | the user's scope (branch / team; superuser: all)  |
| Review assigned employees, assign goals to them              | being the review's reviewer or the employee's     |
|                                                              | reporting manager                                 |
| Approve the appraisal, decide a promotion                    | employees.approve                                 |
| Approve or reject an increment (compensation)                | payroll.committee_approve                         |
| Apply an approved increment to the salary                    | payroll.edit                                      |
| Self-review, acknowledge, raise a disagreement               | being the review's own employee                   |

Approvers must be a second person: never the employee, their reviewer, or the HR user who calibrated the review.
"""
from core.access import employee_in_scope, is_full_access, is_manager_in_charge
from core.permissions import has_perm

PERM_HR = 'performance.manage_cycles'
PERM_APPROVE = 'employees.approve'
PERM_COMPENSATION_APPROVE = 'payroll.committee_approve'
PERM_COMPENSATION_APPLY = 'payroll.edit'


def in_scope(user, employee) -> bool:
    return is_full_access(user) or employee_in_scope(user, employee)


def is_hr(user, review=None) -> bool:
    """HR / admin with appraisal management rights over this review's employee (or any, when no review is given)."""
    if not has_perm(user, PERM_HR):
        return False
    return review is None or in_scope(user, review.employee)


def is_reviewer(user, review) -> bool:
    """The assigned reviewer, or the employee's current reporting manager."""
    return bool(user.pk) and (review.manager_id == user.pk or is_manager_in_charge(user, review.employee))


def can_review(user, review) -> bool:
    return is_reviewer(user, review) or is_hr(user, review)


def _is_second_person(user, review) -> bool:
    return user.pk not in {review.employee_id, review.manager_id, review.calibrated_by_id}


def can_approve(user, review) -> bool:
    return has_perm(user, PERM_APPROVE) and _is_second_person(user, review) and in_scope(user, review.employee)


def can_decide_compensation(user, review) -> bool:
    return (has_perm(user, PERM_COMPENSATION_APPROVE) and _is_second_person(user, review)
            and in_scope(user, review.employee))


def can_apply_compensation(user, review) -> bool:
    return has_perm(user, PERM_COMPENSATION_APPLY) and in_scope(user, review.employee)


def can_view(user, review) -> bool:
    return (review.employee_id == user.pk or can_review(user, review) or can_approve(user, review)
            or can_decide_compensation(user, review) or can_apply_compensation(user, review))
