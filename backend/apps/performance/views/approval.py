"""Management approval of the appraisal (employees.approve), the separate increment decision
(payroll.committee_approve) and promotion decision (employees.approve), applying an approved increment to the salary
(payroll.edit), and the queue of appraisals waiting for the signed-in user's decision. Approvers are always a second
person: never the employee, their reviewer or the HR user who calibrated it (services_appraisal_access)."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.employee_order import employee_id_order
from core.pagination import paginate, paginated_data
from core.responses import success

from ..serializers_appraisal_rows import ROW_RELATIONS, AppraisalRowSerializer
from ..services_appraisal_access import can_apply_compensation, can_approve, can_decide_compensation
from ..services_appraisal_actions import allowed_actions
from ..services_appraisal_approval import (
    APPLICABLE, DECIDABLE, approve, apply_approved_increment, decide_increment, decide_promotion, return_to_hr,
)
from ..services_appraisal_dashboard import reviews_in_scope
from ._shared import ReviewActionView, is_own

QUEUE_ACTIONS = ('approve', 'decide_increment', 'decide_promotion', 'apply_increment')


def _text(request, name: str) -> str:
    return str(request.data.get(name) or '').strip()


class ApproveReviewView(ReviewActionView):
    rule = staticmethod(can_approve)
    done_message = 'Appraisal approved.'

    def act(self, request, review):
        return approve(review, request.user, _text(request, 'remarks'))


class ReturnToHRView(ReviewActionView):
    rule = staticmethod(can_approve)
    done_message = 'Returned to HR for correction.'

    def act(self, request, review):
        return return_to_hr(review, request.user, _text(request, 'reason'))


class IncrementDecisionView(ReviewActionView):
    """POST {decision: approved|rejected, percent | amount, effective_date, remarks}"""
    rule = staticmethod(can_decide_compensation)
    done_message = 'Increment decision recorded.'

    def act(self, request, review):
        return decide_increment(review, request.user, request.data)


class PromotionDecisionView(ReviewActionView):
    """POST {decision: approved|rejected, designation, remarks}"""
    rule = staticmethod(can_approve)
    done_message = 'Promotion decision recorded.'

    def act(self, request, review):
        return decide_promotion(review, request.user, request.data)


class ApplyIncrementView(ReviewActionView):
    """POST — save the approved increment as the employee's new effective-dated salary record (Salary Setup's save)."""
    rule = staticmethod(lambda user, review: not is_own(user, review) and can_apply_compensation(user, review))
    done_message = 'Increment applied to the salary.'

    def act(self, request, review):
        return apply_approved_increment(review, request.user)


class ApprovalQueueView(APIView):
    """GET — appraisals in the user's scope waiting for something only they can do: approve the appraisal, decide an
    increment or promotion, or apply an approved increment."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        candidates = (reviews_in_scope(user).filter(status__in=DECIDABLE + APPLICABLE).exclude(employee=user)
                      .select_related(*ROW_RELATIONS).order_by(*employee_id_order('employee')))
        waiting, actions = [], {}
        for review in candidates:
            if not (can_approve(user, review) or can_decide_compensation(user, review)
                    or can_apply_compensation(user, review)):
                continue
            allowed = allowed_actions(user, review)
            pending = [name for name in QUEUE_ACTIONS if allowed.get(name)]
            if pending:
                waiting.append(review)
                actions[str(review.pk)] = pending
        page, paginator = paginate(waiting, request, default_page_size=50)
        rows = AppraisalRowSerializer(page.object_list, many=True, context={'request': request}).data
        for row in rows:
            row['waiting_for'] = actions.get(str(row['id']), [])
        return success('Approval queue retrieved.', paginated_data(paginator, page, rows))
