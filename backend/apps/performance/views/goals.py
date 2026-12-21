"""The employee's goals: the KRAs / KPIs HR or the reviewer assigned them (views/review_goals.py) for their current
appraisal, and the progress, achievement, self-rating and evidence they record against each. Employees cannot add or
remove goals."""
from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import HasCompletedOnboardingStatus
from core.responses import error, first_error, success

from ..models import Goal, PerformanceReview
from ..serializers import GoalSerializer
from ..serializers_appraisal_setup import GoalProgressSerializer
from ..services_appraisal_cycle import current_review_for
from ..services_appraisal_scoring import scale_for
from ..services_appraisal_workflow import SELF_EDITABLE, mark_draft_saved

SELF_SERVICE = [IsAuthenticated, HasCompletedOnboardingStatus]


# ─── Goals (self-service) ───────────────────────────────────────────────────────

class MyGoalsView(APIView):
    """GET the goals assigned to the employee for their current appraisal."""
    permission_classes = SELF_SERVICE

    def get(self, request):
        review = current_review_for(request.user)
        if review is None:
            return success('No appraisal is open.', [])
        goals = Goal.objects.filter(employee=request.user, cycle=review.cycle).order_by('due_date', 'created_at')
        context = {'hide_manager': not review.published_at}
        return success('Goals retrieved.', GoalSerializer(goals, many=True, context=context).data)


class MyGoalDetailView(APIView):
    """PATCH the employee's progress, achievement, self-rating and evidence on one assigned goal."""
    permission_classes = SELF_SERVICE

    def patch(self, request, pk):
        with transaction.atomic():
            goal = Goal.objects.select_for_update().filter(pk=pk, employee=request.user).first()
            if goal is None:
                return error('Goal not found.', http_status=404)
            review = PerformanceReview.objects.filter(employee=request.user, cycle_id=goal.cycle_id).first()
            if review is None or review.status not in SELF_EDITABLE:
                return error('This goal can no longer be updated: the self-review has been submitted.', http_status=409)
            serializer = GoalProgressSerializer(goal, data=request.data, partial=True, context={'scale': scale_for(review)})
            if not serializer.is_valid():
                return error(first_error(serializer.errors))
            serializer.save()
            mark_draft_saved(review)
        return success('Goal progress saved.', GoalSerializer(goal, context={'hide_manager': True}).data)
