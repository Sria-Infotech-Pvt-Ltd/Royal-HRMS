"""The reviewer's side: the team list, one appraisal in detail, saving and submitting the manager review, and
returning a self-review to the employee. The reviewer is the review's assigned reviewer or the employee's reporting
manager; HR in scope may act for them."""
import logging

from django.db import transaction
from django.db.models import Q
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.access import in_charge_reports
from core.employee_order import employee_id_order
from core.pagination import paginate, paginated_data
from core.responses import error, first_error, success

from ..models import CYCLE_ACTIVE, REVIEW_CANCELLED, REVIEW_SELF_REVIEW, PerformanceReview, ReviewCycle
from ..serializers_appraisal import AppraisalReviewSerializer
from ..serializers_appraisal_setup import AppraisalManagerSaveSerializer
from ..services_appraisal_access import is_reviewer
from ..services_appraisal_cycle import ensure_launched
from ..services_appraisal_scoring import scale_for
from ..services_appraisal_workflow import refresh_manager_score, return_to_employee, submit_manager_review
from ._shared import ReviewActionView, review_data, review_or_error, reviews_as_reviewer

logger = logging.getLogger(__name__)


class TeamReviewListView(APIView):
    """GET — the appraisals the user reviews in every active cycle: their direct reports' and any assigned to them."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cycles = list(ReviewCycle.objects.filter(status=CYCLE_ACTIVE))
        for cycle in cycles:
            ensure_launched(cycle)
        user = request.user
        reviews = (PerformanceReview.objects.filter(cycle__in=cycles)
                   .filter(Q(manager=user) | in_charge_reports(user, 'employee__'))
                   .exclude(employee=user).exclude(status=REVIEW_CANCELLED)
                   .select_related('employee', 'employee__branch_fk', 'cycle', 'manager')
                   .order_by(*employee_id_order('employee'), 'cycle__period_start'))
        page, paginator = paginate(reviews, request, default_page_size=100)
        rows = AppraisalReviewSerializer(page.object_list, many=True, context={'request': request}).data
        return success('Team reviews retrieved.', paginated_data(paginator, page, rows))


class ManagerReviewDetailView(APIView):
    """GET — one appraisal as the user may see it. PATCH — the reviewer saves the manager review (not yet submitted)."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        review, failure = review_or_error(request.user, pk)
        if failure:
            return failure
        return success('Review retrieved.', review_data(review, request))

    def patch(self, request, pk):
        with transaction.atomic():
            review, failure = review_or_error(request.user, pk, reviews_as_reviewer, lock=True)
            if failure:
                return failure
            if review.status != REVIEW_SELF_REVIEW:
                return error('The manager review can be edited only after the self-review is submitted and before it '
                             'goes to HR.', http_status=409)
            serializer = AppraisalManagerSaveSerializer(review, data=request.data, partial=True,
                                                        context={'scale': scale_for(review)})
            if not serializer.is_valid():
                return error(first_error(serializer.errors))
            serializer.save()
            refresh_manager_score(review)
        return success('Manager review saved.', review_data(review, request))


class SubmitManagerReviewView(ReviewActionView):
    rule = staticmethod(reviews_as_reviewer)
    done_message = 'Manager review submitted to HR.'

    def act(self, request, review):
        # The development plan and next check-in are required of the reviewer; HR acting for them may omit them.
        return submit_manager_review(review, request.user, is_reporting_manager=is_reviewer(request.user, review))


class ReturnReviewView(ReviewActionView):
    """POST {reason} — send a submitted self-review back to the employee for correction."""
    rule = staticmethod(reviews_as_reviewer)
    done_message = 'Returned to the employee.'

    def act(self, request, review):
        return return_to_employee(review, request.user, str(request.data.get('reason') or '').strip())
