"""Appraisal cycles (HR: performance.manage_cycles). A cycle is created as a draft with its type, deadlines, who is
eligible, its template and its policy switches; HR previews the eligible employees, then launches it, which activates
it and creates one appraisal per eligible employee. Launching an active cycle again adds only people who have become
eligible since. Several cycles may be active at once (for example an annual and a probation cycle); nobody is put in
two unfinished appraisals at the same time."""
import logging

from django.db import transaction
from django.db.models import Count
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, first_error, success

from ..models import CYCLE_ACTIVE, CYCLE_CLOSED, CYCLE_DRAFT, ReviewCycle
from ..serializers import ReviewCycleSerializer
from ..serializers_appraisal_setup import CycleWriteSerializer
from ..services_appraisal_access import PERM_HR, in_scope
from ..services_appraisal_cycle import close_cycle, launch, preview

logger = logging.getLogger(__name__)
DENIED = 'You do not have permission to manage appraisal cycles.'


def _cycle_data(cycle) -> dict:
    data = ReviewCycleSerializer(cycle).data
    data['review_count'] = getattr(cycle, 'review_count', None)
    if data['review_count'] is None:
        data['review_count'] = cycle.reviews.count()
    data['template_name'] = cycle.template.name if cycle.template_id else ''
    return data


def _get_cycle(pk, *, lock: bool = False):
    cycles = ReviewCycle.objects.select_for_update() if lock else ReviewCycle.objects.all()
    return cycles.filter(pk=pk).first()


def _write_context(request) -> dict:
    return {'employee_in_scope': lambda person: in_scope(request.user, person)}


class ReviewCycleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        cycles = (ReviewCycle.objects.select_related('template').prefetch_related('branches', 'selected_employees')
                  .annotate(review_count=Count('reviews')).order_by('-period_start'))
        page, paginator = paginate(cycles, request, default_page_size=50)
        return success('Review cycles retrieved.',
                       paginated_data(paginator, page, [_cycle_data(cycle) for cycle in page.object_list]))

    def post(self, request):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        serializer = CycleWriteSerializer(data=request.data, context=_write_context(request))
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        cycle = serializer.save(created_by=request.user, status=CYCLE_DRAFT)
        logger.info('Appraisal cycle %s created by user %s', cycle.pk, request.user.pk)
        return success('Appraisal cycle saved as a draft.', _cycle_data(cycle), http_status=201)


class ReviewCycleDetailView(APIView):
    """GET one cycle. PATCH {status: closed} closes it; any other PATCH edits its set-up (not once closed).
    PATCH {status: active} is kept for older screens and launches the cycle."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        cycle = _get_cycle(pk)
        if cycle is None:
            return error('Review cycle not found.', http_status=404)
        return success('Review cycle retrieved.', _cycle_data(cycle))

    def patch(self, request, pk):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        with transaction.atomic():
            cycle = _get_cycle(pk, lock=True)
            if cycle is None:
                return error('Review cycle not found.', http_status=404)
            new_status = request.data.get('status')
            if new_status == CYCLE_CLOSED:
                return self._close(request, cycle)
            if new_status == CYCLE_ACTIVE:
                return CycleLaunchView.launch_response(request, cycle)
            if new_status is not None:
                return error('status must be "active" or "closed".')
            if cycle.status == CYCLE_CLOSED:
                return error('A closed cycle cannot be changed.', http_status=409)
            serializer = CycleWriteSerializer(cycle, data=request.data, partial=True, context=_write_context(request))
            if not serializer.is_valid():
                return error(first_error(serializer.errors))
            serializer.save()
        return success('Appraisal cycle updated.', _cycle_data(cycle))

    @staticmethod
    def _close(request, cycle):
        if cycle.status != CYCLE_ACTIVE:
            return error('Only an active cycle can be closed.', http_status=409)
        completed = close_cycle(cycle)
        logger.info('Appraisal cycle %s closed by user %s (%s completed)', cycle.pk, request.user.pk, completed)
        return success('Appraisal cycle closed.', _cycle_data(cycle))


class CyclePreviewView(APIView):
    """GET — who the cycle would include: eligible employees (with reviewer and template), those without a reviewer,
    those already in it, and those left out because another active cycle already has their open appraisal."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        cycle = _get_cycle(pk)
        if cycle is None:
            return error('Review cycle not found.', http_status=404)
        return success('Eligible employees retrieved.', preview(cycle))


class CycleLaunchView(APIView):
    """POST — activate a draft cycle and create its appraisals, or add newly eligible people to an active one."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        with transaction.atomic():
            cycle = _get_cycle(pk, lock=True)
            if cycle is None:
                return error('Review cycle not found.', http_status=404)
            return self.launch_response(request, cycle)

    @staticmethod
    def launch_response(request, cycle):
        if cycle.status == CYCLE_CLOSED:
            return error('A closed cycle cannot be launched.', http_status=409)
        if cycle.status == CYCLE_DRAFT:
            cycle.status = CYCLE_ACTIVE
            cycle.save(update_fields=['status', 'updated_at'])
        created = launch(cycle, request.user)
        logger.info('Appraisal cycle %s launched by user %s: %s appraisals added', cycle.pk, request.user.pk,
                    len(created))
        data = _cycle_data(cycle)
        data['added'] = len(created)
        return success(f'Cycle launched: {len(created)} appraisals added.', data)
