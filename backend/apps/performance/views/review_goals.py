"""Goals (KRA / KPI) of one appraisal. HR or the reviewer assigns, edits and removes them until the employee submits
the self-review; afterwards the reviewer rates each goal during the manager review."""
from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.responses import error, first_error, success

from ..models import REVIEW_SELF_REVIEW, Goal
from ..serializers import GoalSerializer
from ..serializers_appraisal_setup import GoalAssignSerializer, GoalManagerRatingSerializer
from ..services_appraisal_actions import ROLE_EMPLOYEE, viewer_role
from ..services_appraisal_events import notify, record_event
from ..services_appraisal_scoring import scale_for
from ..services_appraisal_workflow import SELF_EDITABLE, refresh_manager_score
from ._shared import review_or_error, reviews_as_reviewer

LOCKED_MESSAGE = 'Goals can be changed only until the employee submits the self-review.'


def _goal_context(user, review) -> dict:
    return {'hide_manager': viewer_role(user, review) == ROLE_EMPLOYEE and not review.published_at}


class ReviewGoalsView(APIView):
    """GET — the appraisal's goals. POST — assign a new goal to the employee."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        review, failure = review_or_error(request.user, pk)
        if failure:
            return failure
        goals = Goal.objects.filter(employee=review.employee, cycle=review.cycle).order_by('due_date', 'created_at')
        return success('Goals retrieved.', GoalSerializer(goals, many=True, context=_goal_context(request.user, review)).data)

    def post(self, request, pk):
        with transaction.atomic():
            review, failure = review_or_error(request.user, pk, reviews_as_reviewer, lock=True)
            if failure:
                return failure
            if review.status not in SELF_EDITABLE:
                return error(LOCKED_MESSAGE, http_status=409)
            serializer = GoalAssignSerializer(data=request.data)
            if not serializer.is_valid():
                return error(first_error(serializer.errors))
            goal = serializer.save(employee=review.employee, cycle=review.cycle, created_by=request.user)
            record_event(review, 'goals_assigned', request.user, remarks=goal.title, from_status=review.status)
        notify(review.employee, 'Goal assigned',
               f'A goal was assigned to you for {review.cycle.name}: {goal.title}', review, request.user)
        return success('Goal assigned.', GoalSerializer(goal).data, http_status=201)


class ReviewGoalDetailView(APIView):
    """PATCH — before the self-review is submitted, edit the goal's KRA / KPI; during the manager review, give the
    goal-wise manager rating. DELETE — remove a goal before the self-review is submitted."""
    permission_classes = [IsAuthenticated]

    def _load(self, request, pk, goal_id):
        review, failure = review_or_error(request.user, pk, reviews_as_reviewer, lock=True)
        if failure:
            return None, None, failure
        goal = Goal.objects.filter(pk=goal_id, employee_id=review.employee_id, cycle_id=review.cycle_id).first()
        if goal is None:
            return None, None, error('Goal not found.', http_status=404)
        return review, goal, None

    def patch(self, request, pk, goal_id):
        with transaction.atomic():
            review, goal, failure = self._load(request, pk, goal_id)
            if failure:
                return failure
            if review.status in SELF_EDITABLE:
                serializer = GoalAssignSerializer(goal, data=request.data, partial=True)
            elif review.status == REVIEW_SELF_REVIEW:
                serializer = GoalManagerRatingSerializer(goal, data=request.data, partial=True,
                                                         context={'scale': scale_for(review)})
            else:
                return error('This goal can no longer be changed.', http_status=409)
            if not serializer.is_valid():
                return error(first_error(serializer.errors))
            serializer.save()
            if review.status == REVIEW_SELF_REVIEW:
                refresh_manager_score(review)
        return success('Goal saved.', GoalSerializer(goal).data)

    def delete(self, request, pk, goal_id):
        with transaction.atomic():
            review, goal, failure = self._load(request, pk, goal_id)
            if failure:
                return failure
            if review.status not in SELF_EDITABLE:
                return error(LOCKED_MESSAGE, http_status=409)
            title = goal.title
            goal.delete()
            record_event(review, 'goal_removed', request.user, remarks=title, from_status=review.status)
        return success('Goal removed.')
