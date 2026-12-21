import logging

from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.responses import error, success

from ..models import CYCLE_ACTIVE, PerformanceReview, ReviewCycle
from ..services_appraisal_access import can_review, can_view, is_hr
from ..services_appraisal_events import StageError

logger = logging.getLogger(__name__)


def _active_cycle():
    return ReviewCycle.objects.filter(status=CYCLE_ACTIVE).order_by('-period_start').first()


def _resolve_manager(employee):
    """Same fallback chain the Separation module already documents for
    resolving "who approves this employee's stuff" — reporting_manager
    first, reporting_approver (set specifically for manager/HR-role users
    with no manager above them) otherwise."""
    return employee.reporting_manager or employee.reporting_approver


def is_own(user, review) -> bool:
    return user.pk == review.employee_id


def reviews_as_reviewer(user, review) -> bool:
    """The reviewer or HR acting on someone else's appraisal."""
    return not is_own(user, review) and can_review(user, review)


def acts_as_hr(user, review) -> bool:
    return not is_own(user, review) and is_hr(user, review)


def load_review(pk, *, lock: bool = False):
    reviews = PerformanceReview.objects.select_related(
        'employee', 'employee__branch_fk', 'cycle', 'manager', 'calibrated_by', 'approved_by', 'published_by',
    )
    if lock:
        reviews = reviews.select_for_update(of=('self',))
    return reviews.filter(pk=pk).first()


def review_or_error(user, pk, rule=None, *, lock: bool = False):
    """(review, None) when the user may do `rule` on the review, else (None, error response). Someone who may not even
    view the review gets "not found", so nothing is revealed about other people's appraisals."""
    review = load_review(pk, lock=lock)
    if review is None or not can_view(user, review):
        return None, error('Review not found.', http_status=404)
    if rule is not None and not rule(user, review):
        return None, error('You do not have permission to do this.', http_status=403)
    return review, None


def problem_status(problem) -> int:
    return 409 if isinstance(problem, StageError) else 400


def review_data(review, request):
    from ..serializers_appraisal import AppraisalReviewSerializer

    return AppraisalReviewSerializer(review, context={'request': request}).data


class ReviewActionView(APIView):
    """POST one workflow step on one appraisal: lock the row, check who may act (`rule`), run the step (`act`, which
    returns an error message or None), and answer with the appraisal as the actor now sees it."""
    permission_classes = [IsAuthenticated]
    rule = staticmethod(lambda user, review: False)
    done_message = 'Saved.'

    def act(self, request, review) -> str | None:
        raise NotImplementedError

    def post(self, request, pk):
        with transaction.atomic():
            review, failure = review_or_error(request.user, pk, self.rule, lock=True)
            if failure:
                return failure
            problem = self.act(request, review)
            if problem:
                transaction.set_rollback(True)
                return error(problem, http_status=problem_status(problem))
        logger.info('Appraisal %s: %s by user %s', review.pk, type(self).__name__, request.user.pk)
        return success(self.done_message, review_data(review, request))
