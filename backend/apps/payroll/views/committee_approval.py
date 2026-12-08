"""Payroll committee (L1) approval of a calculated payroll: the review queue, one cycle's review status, and a member's decision.
The rules are in apps/payroll/services_committee.py."""
import logging

from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.responses import error, first_error, get_client_ip, success
from apps.payroll import services_committee as committee
from apps.payroll.models import PayrollCycle
from apps.payroll.serializers_committee import (
    DECISION_APPROVE,
    CommitteeDecisionInputSerializer,
    committee_status,
    queue_row,
)
from apps.payroll.views.shared import _is_admin, _resolve_user_branch

logger = logging.getLogger(__name__)


class CommitteePendingCyclesView(APIView):
    """GET — calculated payrolls in this committee member's Company Code scope that the committee has not approved yet, newest
    first. Includes ones the member cannot decide (sent back, prepared by them, already approved by them), each saying why."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not committee.is_member(request.user):
            return error('You are not on the payroll committee.', http_status=403)

        cycles = PayrollCycle.objects.none()
        if committee.is_enabled():
            cycles = PayrollCycle.objects.filter(
                status=PayrollCycle.STATUS_PAYSLIPS_GENERATED, committee_l1_approved_at__isnull=True,
            ).select_related('branch').order_by('-cycle_start')
            if not _is_admin(request.user):
                branch = _resolve_user_branch(request.user)
                cycles = cycles.filter(branch=branch) if branch else PayrollCycle.objects.none()

        page_obj, paginator = paginate(cycles, request)
        rows = [queue_row(request.user, cycle) for cycle in page_obj.object_list]
        return success('Payrolls awaiting committee review retrieved.', paginated_data(paginator, page_obj, rows))


class CycleCommitteeStatusView(APIView):
    """GET — one cycle's committee review: totals, comparison with the previous cycle, per-department totals, and the decisions."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cycle = get_object_or_404(PayrollCycle.objects.select_related('branch', 'processed_by'), pk=pk)
        if not committee.can_view(request.user, cycle):
            return error('Payroll cycle not found.', http_status=404)
        return success('Committee review status retrieved.', committee_status(request.user, cycle))


class CycleCommitteeDecisionView(APIView):
    """POST {"decision": "approve" | "send_back", "note": "..."} — a committee member's L1 decision. A send-back needs a note."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        cycle = get_object_or_404(PayrollCycle, pk=pk)
        if not committee.can_view(request.user, cycle):
            return error('Payroll cycle not found.', http_status=404)

        serializer = CommitteeDecisionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        is_approved = serializer.validated_data['decision'] == DECISION_APPROVE

        try:
            cycle, is_complete = committee.record_decision(
                request.user, cycle.pk, is_approved=is_approved,
                note=serializer.validated_data['note'], ip_address=get_client_ip(request),
            )
        except committee.CommitteeDecisionError as exc:
            return error(exc.message, http_status=exc.http_status)

        if not is_approved:
            message = 'Payroll sent back. The payroll team has been told what to correct.'
        elif is_complete:
            message = 'Payroll approved. The payslips can now be dispatched.'
        else:
            message = 'Your approval is recorded. More committee approvals are needed.'
        cycle = PayrollCycle.objects.select_related('branch', 'processed_by').get(pk=cycle.pk)
        return success(message, committee_status(request.user, cycle))
