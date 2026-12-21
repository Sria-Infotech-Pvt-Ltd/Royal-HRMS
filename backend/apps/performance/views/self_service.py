"""The employee's own appraisal: read it, save the self-review as a draft, submit it, and acknowledge the published
outcome. Progress on assigned goals is in views/goals.py."""
import logging

from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import HasCompletedOnboardingStatus
from core.responses import error, first_error, success

from ..models import PerformanceReview
from ..serializers_appraisal_setup import AppraisalSelfSaveSerializer
from ..services_appraisal_approval import acknowledge
from ..services_appraisal_cycle import current_review_for
from ..services_appraisal_scoring import scale_for
from ..services_appraisal_workflow import SELF_EDITABLE, mark_draft_saved, submit_self_review
from ._shared import ReviewActionView, is_own, problem_status, review_data

logger = logging.getLogger(__name__)
SELF_SERVICE = [IsAuthenticated, HasCompletedOnboardingStatus]


def _locked_current_review(user):
    review = current_review_for(user)
    if review is None:
        return None
    return PerformanceReview.objects.select_for_update(of=('self',)).select_related('cycle', 'employee').get(pk=review.pk)


class MyReviewView(APIView):
    """GET the employee's current appraisal (None when no cycle includes them); PATCH saves the self-review draft."""
    permission_classes = SELF_SERVICE

    def get(self, request):
        review = current_review_for(request.user)
        if review is None:
            # success() turns data=None into {}; the screen needs a real null to tell "no appraisal" apart.
            return Response({'status': 'success', 'message': 'You have no appraisal open right now.', 'data': None})
        return success('Review retrieved.', review_data(review, request))

    def patch(self, request):
        with transaction.atomic():
            review = _locked_current_review(request.user)
            if review is None:
                return error('You have no appraisal open right now.', http_status=409)
            if review.status not in SELF_EDITABLE:
                return error('Your self-review has already been submitted for this cycle.', http_status=409)
            serializer = AppraisalSelfSaveSerializer(review, data=request.data, partial=True,
                                                     context={'scale': scale_for(review)})
            if not serializer.is_valid():
                return error(first_error(serializer.errors))
            serializer.save()
            mark_draft_saved(review)
        return success('Self-review saved as a draft.', review_data(review, request))


class SubmitMyReviewView(APIView):
    permission_classes = SELF_SERVICE

    def post(self, request):
        with transaction.atomic():
            review = _locked_current_review(request.user)
            if review is None:
                return error('You have no appraisal open right now.', http_status=409)
            problem = submit_self_review(review, request.user)
            if problem:
                transaction.set_rollback(True)
                return error(problem, http_status=problem_status(problem))
        logger.info('Self-review %s submitted by user %s', review.pk, request.user.pk)
        return success('Self-review submitted to your reviewer.', review_data(review, request))


class AcknowledgeReviewView(ReviewActionView):
    """POST {comment, disagree, disagreement_remarks} — the employee confirms they have read the published outcome."""
    permission_classes = SELF_SERVICE
    rule = staticmethod(is_own)
    done_message = 'Outcome acknowledged.'

    def act(self, request, review):
        return acknowledge(review, request.user, request.data)
