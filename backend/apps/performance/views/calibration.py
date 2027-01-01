"""HR steps on an appraisal: calibrate and forward, return to the manager, assign a reviewer, publish, cancel.
HR = performance.manage_cycles with the employee in scope, never on their own appraisal."""
from django.core.exceptions import ValidationError as DjangoValidationError

from ..services_appraisal_access import in_scope
from ..services_appraisal_approval import cancel, publish
from ..services_appraisal_workflow import assign_reviewer, calibrate_and_forward, return_to_manager
from ._shared import ReviewActionView, acts_as_hr


def _reason(request) -> str:
    return str(request.data.get('reason') or '').strip()


class CalibrateReviewView(ReviewActionView):
    """POST {mode: accept|adjust, final_rating, reason, hr_increment_percent, hr_increment_amount,
    hr_recommend_promotion, hr_proposed_designation, hr_training_recommendation, hr_internal_remarks}"""
    rule = staticmethod(acts_as_hr)
    done_message = 'Calibration saved and forwarded.'

    def act(self, request, review):
        return calibrate_and_forward(review, request.user, request.data)


class ReturnToManagerView(ReviewActionView):
    rule = staticmethod(acts_as_hr)
    done_message = 'Returned to the manager.'

    def act(self, request, review):
        return return_to_manager(review, request.user, _reason(request))


class AssignReviewerView(ReviewActionView):
    """POST {reviewer: user id} — for an employee without a reporting manager, or to change who reviews."""
    rule = staticmethod(acts_as_hr)
    done_message = 'Reviewer assigned.'

    def act(self, request, review):
        from apps.accounts.models import User

        try:
            reviewer = User.objects.filter(pk=request.data.get('reviewer'), is_active=True, login_disabled=False).first()
        except (TypeError, ValueError, DjangoValidationError):
            reviewer = None
        if reviewer is not None and not in_scope(request.user, reviewer):
            return 'You can only assign a reviewer from the employees you manage.'
        return assign_reviewer(review, request.user, reviewer)


class PublishReviewView(ReviewActionView):
    rule = staticmethod(acts_as_hr)
    done_message = 'Appraisal published to the employee.'

    def act(self, request, review):
        return publish(review, request.user)


class CancelReviewView(ReviewActionView):
    rule = staticmethod(acts_as_hr)
    done_message = 'Appraisal cancelled.'

    def act(self, request, review):
        return cancel(review, request.user, _reason(request))
