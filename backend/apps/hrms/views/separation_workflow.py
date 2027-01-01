from core.access import can_manage_branch, can_manage_team, is_direct_report
import logging

from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from core.permissions import HasCompletedOnboardingStatus
from rest_framework.views import APIView

from core.responses import error, first_error, success

from ..models import (
    APPROVAL_APPROVED, APPROVAL_PENDING, APPROVAL_REJECTED,
    SEP_APPROVED, SEP_CLEARANCE_MANAGER, SEP_PENDING, SEP_REJECTED, SEP_STAGE2_PENDING,
    SEP_STAGE_BRANCH_ADMIN, SEP_STAGE_HR, SEP_STAGE_MANAGER,
    SEP_SETTLEMENT_DRAFT, SEP_SETTLEMENT_FINALIZED,
    SeparationApprovalStage, SeparationClearance, SeparationDocument,
    SeparationHandoverTask, SeparationRequest, SeparationSettlement,
)
from ..serializers import (
    SeparationActivitySerializer, SeparationClearanceSerializer, SeparationDocumentCreateSerializer,
    SeparationDocumentSerializer, SeparationHandoverTaskCreateSerializer,
    SeparationHandoverTaskSerializer, SeparationRequestSerializer, SeparationSettlementSerializer,
)
from ..services_settlement import compute_draft, negative_net_message, recompute_net_payable
from .separation import _has_perm, _is_stage_approver, _log, _user_branch

logger = logging.getLogger(__name__)

SELF_APPROVAL_MESSAGE = (
    'You submitted this separation request, so you cannot also approve, clear or finalise it. '
    'Another approver has to take this step.'
)


def segregation_problem(user, sep_request, step: str):
    """Requester != approver, at every step and on the server (not only in the UI).

    Returns an error response when `user` raised this request, else None. A small team that genuinely has one person doing
    everything can switch the rule off with settings.SEPARATION_ALLOW_REQUESTER_APPROVAL (env SEPARATION_ALLOW_REQUESTER_APPROVAL=true);
    while it is on, every such step is still allowed but recorded as a `separation_self_approval_override` audit entry."""
    from django.conf import settings

    from apps.accounts.models import AuditLog

    if sep_request.created_by_id != user.id:
        return None
    if not getattr(settings, 'SEPARATION_ALLOW_REQUESTER_APPROVAL', False):
        return error(SELF_APPROVAL_MESSAGE, data={'requester': SELF_APPROVAL_MESSAGE}, http_status=status.HTTP_403_FORBIDDEN)
    AuditLog.objects.create(
        user=user, action='separation_self_approval_override', module='separation', object_id=str(sep_request.id),
        changes={'step': step, 'request_number': sep_request.request_number}, branch=sep_request.employee.branch or '',
    )
    return None


def _get_visible_request(request_id: str, user):
    try:
        sep_request = SeparationRequest.objects.select_related('employee').get(id=request_id)
    except SeparationRequest.DoesNotExist:
        return None, error('Separation request not found.', http_status=status.HTTP_404_NOT_FOUND)
    is_own  = sep_request.employee_id == user.id
    # A stage's named approver reads what the separation page shows (tasks, clearances, documents, activity); every write
    # here still checks its own permission (own request, separation.approve or payroll.edit).
    can_see = (
        is_own or _has_perm(user, 'separation.approve') or _has_perm(user, 'employees.view')
        or _is_stage_approver(user, sep_request)
    )
    if not can_see:
        return None, error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
    return sep_request, None


def _can_action_stage(user, sep_request, stage) -> bool:
    if sep_request.employee_id == user.id:
        return False
    if _has_perm(user, 'settings.edit'):
        return True
    if stage.stage == SEP_STAGE_MANAGER:
        if stage.approver_id:
            return stage.approver_id == user.id
        branch = _user_branch(user)
        return _has_perm(user, 'separation.approve') and (not branch or branch == _user_branch(sep_request.employee))
    if stage.stage == SEP_STAGE_BRANCH_ADMIN:
        return bool(
            can_manage_branch(user)
            and _user_branch(user) == _user_branch(sep_request.employee)
        )
    if stage.stage == SEP_STAGE_HR:
        if stage.approver_id:
            return stage.approver_id == user.id
        branch = _user_branch(user)
        return _has_perm(user, 'separation.approve') and (not branch or branch == _user_branch(sep_request.employee))
    return False


# ─── Approval stages ────────────────────────────────────────────────────────────

class SeparationApprovalStageActionView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, request_id: str, stage_id: str):
        try:
            stage = SeparationApprovalStage.objects.select_related('request', 'request__employee').get(
                id=stage_id, request_id=request_id,
            )
        except SeparationApprovalStage.DoesNotExist:
            return error('Approval stage not found.', http_status=status.HTTP_404_NOT_FOUND)

        sep_request = stage.request
        if sep_request.status not in (SEP_PENDING, SEP_STAGE2_PENDING):
            # The request itself was already rejected/approved/cancelled —
            # possibly via a different stage or the employee cancelling —
            # while this stage's own row was left PENDING. Without this
            # check, acting on that stale stage silently overwrites the
            # already-final request status (e.g. re-approving over a
            # rejection from an earlier stage).
            return error(f'This separation request is already {sep_request.status}.')
        if stage.status != APPROVAL_PENDING:
            return error(f'This stage has already been {stage.status}.')
        earlier_pending = SeparationApprovalStage.objects.filter(
            request=sep_request, sequence__lt=stage.sequence, status=APPROVAL_PENDING,
        ).exists()
        if earlier_pending:
            return error('An earlier approval stage is still pending.')
        if not _can_action_stage(request.user, sep_request, stage):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        blocked = segregation_problem(request.user, sep_request, stage.stage)
        if blocked:
            return blocked

        action = request.data.get('action')
        if action not in ('approve', 'reject'):
            return error('Action must be "approve" or "reject".')

        remarks = (request.data.get('remarks') or '').strip()
        if action == 'reject' and not remarks:
            # The employee is told why; a rejection with no reason is not allowed at any stage.
            return error('A reason is required to reject a separation request.', data={'remarks': 'A reason is required.'})
        stage.status      = APPROVAL_APPROVED if action == 'approve' else APPROVAL_REJECTED
        stage.approver     = request.user  # records who actually acted, even for an unresolved/fallback stage
        stage.remarks      = remarks
        stage.actioned_at  = timezone.now()
        stage.save()

        if action == 'reject':
            sep_request.status = SEP_REJECTED
        else:
            still_pending = sep_request.approval_stages.filter(status=APPROVAL_PENDING).exists()
            sep_request.status = SEP_STAGE2_PENDING if still_pending else SEP_APPROVED
        sep_request.save(update_fields=['status', 'updated_at'])

        suffix = f' — "{remarks}"' if remarks else ''
        _log(sep_request, request.user, f'{stage.get_stage_display()} {action}d by {request.user.full_name}.{suffix}')
        logger.info('Separation stage %s %sd on request %s by %s', stage.id, action, sep_request.id, request.user.email)
        return success(
            f'{stage.get_stage_display()} {action}d.',
            SeparationRequestSerializer(sep_request, context={'request': request}).data,
        )


# ─── KT / Handover tasks ────────────────────────────────────────────────────────

class SeparationHandoverTaskListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        tasks = sep_request.handover_tasks.select_related('assigned_to', 'created_by').all()
        return success('Handover tasks retrieved.', SeparationHandoverTaskSerializer(tasks, many=True).data)

    def post(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        is_own      = sep_request.employee_id == request.user.id
        has_approve = _has_perm(request.user, 'separation.approve')
        # Self-service add is only for a plain employee documenting their own
        # handover — an HR/Manager/Branch Admin approver loses that allowance
        # on their OWN request, so they can't both raise and manage their exit.
        if not (is_own != has_approve):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)

        serializer = SeparationHandoverTaskCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        # A manager or HR handling their OWN separation can't offload their handover
        # onto their own direct report — that's exactly the accountability the KT
        # step exists to enforce. Assigning within their team must go through
        # someone else (e.g. the approver) instead.
        assigned_to = serializer.validated_data.get('assigned_to')
        is_manager_or_hr = can_manage_team(request.user) or _has_perm(request.user, 'separation.approve')
        if is_own and is_manager_or_hr and assigned_to and is_direct_report(request.user, assigned_to):
            return error('You cannot assign your own separation handover task to a member of your team.')

        task = SeparationHandoverTask.objects.create(
            request=sep_request, created_by=request.user, **serializer.validated_data,
        )
        _log(sep_request, request.user, f'Handover task "{task.task}" added by {request.user.full_name}.')
        return success('Handover task added.', SeparationHandoverTaskSerializer(task).data, http_status=status.HTTP_201_CREATED)


class SeparationHandoverTaskDetailView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def _get_task(self, request_id: str, task_id: str, user):
        try:
            task = SeparationHandoverTask.objects.select_related('request', 'request__employee', 'assigned_to').get(
                id=task_id, request_id=request_id,
            )
        except SeparationHandoverTask.DoesNotExist:
            return None, error('Handover task not found.', http_status=status.HTTP_404_NOT_FOUND)
        is_own  = task.request.employee_id == user.id
        can_see = is_own or _has_perm(user, 'separation.approve') or _has_perm(user, 'employees.view')
        if not can_see:
            return None, error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        return task, None

    def patch(self, request, request_id: str, task_id: str):
        task, err = self._get_task(request_id, task_id, request.user)
        if err:
            return err
        user       = request.user
        can_manage = _has_perm(user, 'separation.approve') or task.request.employee_id == user.id

        if 'is_completed' in request.data:
            if not (can_manage or task.assigned_to_id == user.id):
                return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
            completed = bool(request.data.get('is_completed'))
            task.is_completed = completed
            task.completed_at = timezone.now() if completed else None
            task.save(update_fields=['is_completed', 'completed_at', 'updated_at'])
        else:
            if not can_manage:
                return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
            serializer = SeparationHandoverTaskCreateSerializer(task, data=request.data, partial=True)
            if not serializer.is_valid():
                return error(first_error(serializer.errors))

            is_own = task.request.employee_id == user.id
            is_manager_or_hr = can_manage_team(user) or _has_perm(user, 'separation.approve')
            assigned_to = serializer.validated_data.get('assigned_to')
            if is_own and is_manager_or_hr and assigned_to and is_direct_report(user, assigned_to):
                return error('You cannot assign your own separation handover task to a member of your team.')

            serializer.save()

        _log(task.request, user, f'Handover task "{task.task}" updated by {user.full_name}.')
        return success('Handover task updated.', SeparationHandoverTaskSerializer(task).data)

    def delete(self, request, request_id: str, task_id: str):
        task, err = self._get_task(request_id, task_id, request.user)
        if err:
            return err
        user = request.user
        if not (_has_perm(user, 'separation.approve') or task.created_by_id == user.id):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        _log(task.request, user, f'Handover task "{task.task}" removed by {user.full_name}.')
        task.delete()
        return success('Handover task deleted.')


# ─── Clearances ─────────────────────────────────────────────────────────────────

class SeparationClearanceListView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        clearances = sep_request.clearances.select_related('cleared_by').all()
        return success('Clearances retrieved.', SeparationClearanceSerializer(clearances, many=True, context={'request': request}).data)


class SeparationClearanceActionView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, request_id: str, clearance_id: str):
        try:
            clearance = SeparationClearance.objects.select_related('request', 'request__employee').get(
                id=clearance_id, request_id=request_id,
            )
        except SeparationClearance.DoesNotExist:
            return error('Clearance record not found.', http_status=status.HTTP_404_NOT_FOUND)

        sep_request = clearance.request
        user        = request.user
        if sep_request.employee_id == user.id:
            return error('You cannot clear your own separation.', http_status=status.HTTP_403_FORBIDDEN)
        if sep_request.status not in (SEP_PENDING, SEP_STAGE2_PENDING, SEP_APPROVED):
            # Clearances (IT/Finance/HR/Manager handover) only make sense for
            # a request that's still moving forward — not one already
            # rejected or cancelled elsewhere while this clearance row was
            # left PENDING.
            return error(f'This separation request is already {sep_request.status}.')
        if clearance.status != APPROVAL_PENDING:
            return error(f'This clearance has already been {clearance.status}.')

        can_action = _has_perm(user, 'separation.approve')
        if not can_action and clearance.clearance_type == SEP_CLEARANCE_MANAGER:
            from apps.accounts.services_reporting_line import resolve_manager
            chief = resolve_manager(sep_request.employee)
            can_action = bool(chief and chief.id == user.id)
        if not can_action:
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        blocked = segregation_problem(user, sep_request, f'clearance:{clearance.clearance_type}')
        if blocked:
            return blocked

        action = request.data.get('action')
        if action not in ('approve', 'reject'):
            return error('Action must be "approve" or "reject".')

        clearance.status      = APPROVAL_APPROVED if action == 'approve' else APPROVAL_REJECTED
        clearance.cleared_by   = user
        clearance.remarks      = (request.data.get('remarks') or '').strip()
        clearance.actioned_at  = timezone.now()
        clearance.save()

        _log(sep_request, user, f'{clearance.get_clearance_type_display()} {action}d by {user.full_name}.')
        return success(
            f'{clearance.get_clearance_type_display()} {action}d.',
            SeparationClearanceSerializer(clearance, context={'request': request}).data,
        )


# ─── Settlement (Full & Final) ───────────────────────────────────────────────────
# Viewing follows the same visibility as the rest of the request (employee
# sees their own, HR/managers with view rights see anyone's); editing the
# manual line items and finalizing are both gated on payroll.edit — a
# deliberately separate permission from separation.approve, since this is
# money leaving the company, not a workflow sign-off (see
# SeparationSettlementSerializer.get_can_edit()).

class SeparationSettlementView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def _current_settlement(self, sep_request):
        """A finalized settlement is a frozen record — returned as-is.
        Otherwise (no row yet, or still draft) recomputes from current
        payroll/leave data so the numbers never go stale while HR is
        still reviewing them."""
        existing = getattr(sep_request, 'settlement', None)
        if existing and existing.status == SEP_SETTLEMENT_FINALIZED:
            return existing
        return compute_draft(sep_request)

    def get(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        settlement = self._current_settlement(sep_request)
        return success(
            'Settlement retrieved.',
            SeparationSettlementSerializer(settlement, context={'request': request}).data,
        )

    def patch(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only Payroll/Finance can edit a settlement.', http_status=status.HTTP_403_FORBIDDEN)

        settlement = self._current_settlement(sep_request)
        serializer = SeparationSettlementSerializer(settlement, data=request.data, partial=True)
        if not serializer.is_valid():
            # `data` carries every field's errors so the form can show each one beside its own input.
            return error(first_error(serializer.errors), data=serializer.errors)
        settlement = serializer.save()
        recompute_net_payable(settlement)
        settlement.save()
        _log(sep_request, request.user, f'Settlement updated by {request.user.full_name}.')
        return success(
            'Settlement updated.',
            SeparationSettlementSerializer(settlement, context={'request': request}).data,
        )


class SeparationSettlementFinalizeView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only Payroll/Finance can finalize a settlement.', http_status=status.HTTP_403_FORBIDDEN)
        # HRM-02: money is only settled for a separation that has been approved - not one that is still pending, was
        # rejected or cancelled. A draft can still be prepared and edited earlier; only finalizing is gated.
        if sep_request.status != SEP_APPROVED:
            return error(
                'The settlement can only be finalized after the separation request has been approved.',
                http_status=status.HTTP_409_CONFLICT,
            )
        if not hasattr(sep_request, 'settlement'):
            return error('Compute the settlement before finalizing it.', http_status=status.HTTP_400_BAD_REQUEST)
        blocked = segregation_problem(request.user, sep_request, 'settlement_finalize')
        if blocked:
            return blocked

        settlement = sep_request.settlement
        if settlement.status == SEP_SETTLEMENT_FINALIZED:
            return error('This settlement is already finalized.')
        # A draft is recomputed from live payroll data, so the net can have gone negative since the last edit.
        recompute_net_payable(settlement)
        if settlement.net_payable_amount < 0 and not settlement.is_recovery:
            return error(
                negative_net_message(settlement.net_payable_amount),
                data={'is_recovery': [negative_net_message(settlement.net_payable_amount)]},
            )

        settlement.status       = SEP_SETTLEMENT_FINALIZED
        settlement.finalized_by = request.user
        settlement.finalized_at = timezone.now()
        settlement.save()
        _log(sep_request, request.user, f'Settlement finalized by {request.user.full_name} — net payable ₹{settlement.net_payable_amount}.')
        return success(
            'Settlement finalized.',
            SeparationSettlementSerializer(settlement, context={'request': request}).data,
        )


# ─── Documents ──────────────────────────────────────────────────────────────────

class SeparationDocumentListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        docs = sep_request.documents.select_related('uploaded_by').all()
        return success('Documents retrieved.', SeparationDocumentSerializer(docs, many=True, context={'request': request}).data)

    def post(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        is_own = sep_request.employee_id == request.user.id
        if not (is_own or _has_perm(request.user, 'separation.approve')):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)

        serializer = SeparationDocumentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        doc = SeparationDocument.objects.create(
            request=sep_request, uploaded_by=request.user, **serializer.validated_data,
        )
        _log(sep_request, request.user, f'{doc.get_document_type_display()} uploaded by {request.user.full_name}.')
        return success(
            'Document uploaded.',
            SeparationDocumentSerializer(doc, context={'request': request}).data,
            http_status=status.HTTP_201_CREATED,
        )


class SeparationDocumentDetailView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def delete(self, request, request_id: str, document_id: str):
        try:
            doc = SeparationDocument.objects.select_related('request').get(id=document_id, request_id=request_id)
        except SeparationDocument.DoesNotExist:
            return error('Document not found.', http_status=status.HTTP_404_NOT_FOUND)
        user = request.user
        if not (_has_perm(user, 'separation.approve') or doc.uploaded_by_id == user.id):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        _log(doc.request, user, f'{doc.get_document_type_display()} removed by {user.full_name}.')
        doc.delete()
        return success('Document deleted.')


# ─── Activity log ───────────────────────────────────────────────────────────────

class SeparationActivityListView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request, request_id: str):
        sep_request, err = _get_visible_request(request_id, request.user)
        if err:
            return err
        activities = sep_request.activities.select_related('actor').all()
        return success('Activity retrieved.', SeparationActivitySerializer(activities, many=True).data)
