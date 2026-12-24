from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.employee_order import employee_id_order
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from core.responses import error, success

from ..models import CYCLE_ACTIVE, PerformanceReview, ReviewCycle
from ..serializers_appraisal_rows import ROW_RELATIONS, AppraisalRowSerializer
from ..services_appraisal_access import PERM_HR
from ..services_appraisal_cycle import ensure_launched
from ..services_appraisal_dashboard import filter_options, filtered_reviews, stats
from ._shared import _active_cycle

RECENT_CYCLES = 12


def _cycle_choices() -> list:
    cycles = ReviewCycle.objects.exclude(status='draft').order_by('-period_start')[:RECENT_CYCLES]
    return [{'id': str(cycle.pk), 'name': cycle.name, 'status': cycle.status, 'cycle_type': cycle.cycle_type}
            for cycle in cycles]


# ─── HR queue + KPIs ─────────────────────────────────────────────────────────

class HRReviewQueueView(APIView):
    """GET — the HR dashboard and Review Queue in one: real counts for the Overview cards and one page of appraisals,
    both for the same filters (?cycle, branch, department, employee_type, search) and, for the list only, the chosen
    card or stage (?card, status). Without ?cycle every active cycle is included. Only employees in the user's scope
    are counted or listed."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, PERM_HR):
            return error('Permission denied.', http_status=403)
        for cycle in ReviewCycle.objects.filter(status=CYCLE_ACTIVE, launched_at__isnull=True):
            ensure_launched(cycle)
        params = request.query_params
        reviews = (filtered_reviews(request.user, params).select_related(*ROW_RELATIONS)
                   .order_by(*employee_id_order('employee'), '-cycle__period_start'))
        page, paginator = paginate(reviews, request, default_page_size=20)
        return success('HR review queue retrieved.', {
            'cycles': _cycle_choices(),
            'stats': stats(request.user, params),
            'filters': filter_options(request.user, params),
            'reviews': paginated_data(paginator, page, AppraisalRowSerializer(page.object_list, many=True, context={'request': request}).data),
        })


class AppraisalBannerSummaryView(APIView):
    """A tiny read-only endpoint just for the Employee Directory banner —
    active cycle name + a one-line submitted-vs-total summary, gated the
    same way as the full HR queue."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # `data=None` on the shared success() helper is coerced to `{}` (see
        # core/responses.py), not JSON null — so "nothing to show" is a
        # dict with no 'cycle_name' key, not a null payload. Consumers
        # (AppraisalBanner.tsx) check for that key's presence, not truthiness
        # of the payload itself.
        if not _has_perm(request.user, PERM_HR):
            return success('No active review cycle.', {})
        cycle = _active_cycle()
        if not cycle:
            return success('No active review cycle.', {})
        reviews = PerformanceReview.objects.filter(cycle=cycle).exclude(status='cancelled').select_related('employee')
        total = reviews.count()
        self_done = reviews.exclude(self_submitted_at__isnull=True).count()
        latest = reviews.order_by('-updated_at').first()
        return success('Active cycle summary retrieved.', {
            'cycle_name': cycle.name,
            'total': total,
            'self_reviews_done': self_done,
            'latest_employee_name': latest.employee.full_name if latest else None,
            'latest_employee_code': latest.employee.employee_id if latest else None,
            'latest_status_display': latest.get_status_display() if latest else None,
        })
