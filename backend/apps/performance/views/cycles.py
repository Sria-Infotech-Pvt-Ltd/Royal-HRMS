import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success

from .. import services_start_appraisal
from ..models import CYCLE_ACTIVE, ReviewCycle
from ..serializers import ReviewCycleCreateSerializer, ReviewCycleSerializer, StartAppraisalSerializer
from ._shared import _active_cycle

logger = logging.getLogger(__name__)


# ─── Review Cycles (admin) ──────────────────────────────────────────────────────

class ReviewCycleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'performance.manage_cycles'):
            return error('Permission denied.', http_status=403)
        cycles = ReviewCycle.objects.all()
        return success('Review cycles retrieved.', ReviewCycleSerializer(cycles, many=True).data)

    def post(self, request):
        if not _has_perm(request.user, 'performance.manage_cycles'):
            return error('Permission denied.', http_status=403)
        serializer = ReviewCycleCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        cycle = serializer.save(created_by=request.user)
        logger.info('Review cycle "%s" created by %s', cycle.name, request.user.email)
        return success('Review cycle created.', ReviewCycleSerializer(cycle).data, http_status=201)


class ReviewCycleDetailView(APIView):
    """PATCH — the only transition an admin drives by hand is
    draft -> active or active -> closed; the daily
    close_expired_review_cycles task handles the date-driven active ->
    closed transition automatically (see tasks.py)."""
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not _has_perm(request.user, 'performance.manage_cycles'):
            return error('Permission denied.', http_status=403)
        try:
            cycle = ReviewCycle.objects.get(pk=pk)
        except ReviewCycle.DoesNotExist:
            return error('Review cycle not found.', http_status=404)

        new_status = request.data.get('status')
        if new_status not in ('active', 'closed'):
            return error('status must be "active" or "closed".')
        if new_status == 'active':
            active = _active_cycle()
            if active and active.pk != cycle.pk:
                return error(f'"{active.name}" is already active — close it first.', http_status=409)
        cycle.status = new_status
        cycle.save(update_fields=['status', 'updated_at'])
        return success('Review cycle updated.', ReviewCycleSerializer(cycle).data)


class StartAppraisalView(APIView):
    """POST /performance/cycles/<id>/start/ — HR opens the active cycle's reviews for everyone, one or more branches, or a chosen list
    of employees. `dry_run: true` only reports what would happen (the confirmation step); without it the missing reviews are created."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'performance.manage_cycles'):
            return error('Permission denied.', http_status=403)
        try:
            cycle = ReviewCycle.objects.get(pk=pk)
        except ReviewCycle.DoesNotExist:
            return error('Review cycle not found.', http_status=404)
        if cycle.status != CYCLE_ACTIVE:
            return error('Appraisals can only be started for the active cycle. Activate this cycle first.', http_status=409)
        serializer = StartAppraisalSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        scope = serializer.validated_data
        if scope['dry_run']:
            return success('Preview ready.', services_start_appraisal.plan(cycle, scope))
        result = services_start_appraisal.start(cycle, scope, actor=request.user, ip_address=get_client_ip(request))
        logger.info('Appraisals started for cycle "%s" by %s: %s created', cycle.name, request.user.email, result['created'])
        return success(f'{result["created"]} appraisal(s) started.', result, http_status=201 if result['created'] else 200)
