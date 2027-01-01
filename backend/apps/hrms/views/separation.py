from core.permissions import has_perm
from core.access import can_manage_team, in_charge_reports
import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from core.permissions import HasCompletedOnboardingStatus
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.responses import error, first_error, success

from ..models import (
    APPROVAL_PENDING, APPROVAL_REJECTED,
    SEP_APPROVED, SEP_PENDING, SEP_REJECTED, SEP_STAGE2_PENDING,
    SEP_STAGE_HR, SEP_CLEARANCE_TYPE_CHOICES,
    SEPARATION_NOTICE_PERIOD_APPLICABLE_TYPES, SEPARATION_REASON_APPLICABLE_TYPES,
    SEPARATION_REASON_CHOICES, SEPARATION_SELF_SERVICE_TYPES, SEPARATION_TYPE_CHOICES,
    SeparationActivity, SeparationApprovalStage, SeparationClearance, SeparationRequest,
    SeparationRequestNumberSequence,
)
from ..serializers import SeparationRequestCreateSerializer, SeparationRequestSerializer, _stage_actionable
from ..services_separation_notice import set_notice

logger = logging.getLogger(__name__)

_ACTIVE_STATUSES = (SEP_PENDING, SEP_STAGE2_PENDING, SEP_APPROVED)


class SeparationTypeListView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request):
        # Same gate the frontend's "Employee" picker itself uses
        # (frontend/app/dashboard/separation/_access.ts's canPickEmployee) —
        # anyone without it can only file for themselves, so they only ever
        # see the voluntary types (Resignation/Retirement/Other). HR-only
        # types (Termination, Layoff, End of Contract, Absconding, Death)
        # only make sense filed by HR, on someone's behalf.
        can_pick_employee = _has_perm(request.user, 'employees.view') or _has_perm(request.user, 'settings.edit')
        choices = SEPARATION_TYPE_CHOICES if can_pick_employee else [
            (key, label) for key, label in SEPARATION_TYPE_CHOICES if key in SEPARATION_SELF_SERVICE_TYPES
        ]
        # reason_applicable/notice_period_applicable tell the form which
        # fields to actually show once this type is picked — see
        # SEPARATION_REASON_APPLICABLE_TYPES's own comment for why these
        # aren't just "always shown, sometimes optional".
        types = [
            {
                'value': key, 'label': label,
                'reason_applicable': key in SEPARATION_REASON_APPLICABLE_TYPES,
                'notice_period_applicable': key in SEPARATION_NOTICE_PERIOD_APPLICABLE_TYPES,
            }
            for key, label in choices
        ]
        return success('Separation types retrieved.', types)


class SeparationNoticePeriodView(APIView):
    """GET /separation/notice-period/?employee_id= : the notice that person has to give today; without an ID, your own."""
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request):
        from apps.accounts.models import User
        from apps.accounts.services_notice_period import notice_summary
        from apps.accounts.views.shared import _employee_out_of_scope_strict

        employee, employee_id = request.user, (request.query_params.get('employee_id') or '').strip()
        if employee_id and employee_id != request.user.employee_id:
            if not _has_perm(request.user, 'employees.view'):
                return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
            employee = User.objects.filter(employee_id=employee_id).first()
            if employee is None or _employee_out_of_scope_strict(request.user, employee):
                return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Notice period retrieved.', notice_summary(employee))


class SeparationReasonListView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request):
        reasons = [{'value': key, 'label': label} for key, label in SEPARATION_REASON_CHOICES]
        return success('Separation reasons retrieved.', reasons)


def _has_perm(user, codename: str) -> bool:
    return has_perm(user, codename)


def _user_branch(user) -> str:
    return (getattr(user, 'branch', '') or '').strip()


def _is_stage_approver(user, sep_request) -> bool:
    """Named as the approver of one of the request's stages (the employee's manager, often found from the org chart, or their
    assigned HR). That person may decide the stage without separation.approve (_can_action_stage), so they may also see it."""
    return any(stage.approver_id == user.id for stage in sep_request.approval_stages.all())


def _assigned_stage_filter(user) -> Q:
    """The queue counterpart of _is_stage_approver: requests with a stage naming this person, never their own request."""
    return Q(approval_stages__approver=user) & ~Q(employee=user)


def _approval_scope_filter(user) -> Q:
    """Scope filter for the HR/manager separation queue — excludes the viewer's own requests."""
    if _has_perm(user, 'settings.edit'):
        return ~Q(employee=user)
    if can_manage_team(user):
        return in_charge_reports(user, 'employee__') & ~Q(employee=user)
    branch = _user_branch(user)
    branch_q = Q(employee__branch__iexact=branch) if branch else Q()
    return branch_q & ~Q(employee=user)


def _resolve_separation_chain(employee):
    """
    Build the approval chain for a separating employee, in action order —
    keyed off the SEPARATING employee's own role, not the requester's:

    - Manager (role.can_manage_team):   [HR, Branch Admin]           — 2 stages
    - HR-tier (see below):              [Branch Admin]               — 1 stage
    - Everyone else (regular employee): [Department Manager, HR]     — 2 stages

    "HR-tier" means the employee's own role holds separation.approve (or the
    settings.edit bypass) — i.e. the employee IS someone who'd normally be
    approving other people's separations (hr, branch_admin, system_admin).
    This check must run AFTER the can_manage_team check above, because every
    manager role is also granted separation.approve (accounts migration
    0063) — checking permission first would misroute every manager into the
    single-stage HR-tier branch instead of their own 2-stage one.

    The Manager and HR approver slots are left unresolved (None)
    whenever they can't be pinned to one specific person (no unit chief
    resolved, employee IS that chief, no HR assigned, etc.) — an
    unresolved stage then falls back to any separation.approve holder in the
    employee's branch (see _stage_actionable in serializers.py and
    _can_action_stage in views/separation_workflow.py). Branch Admin is
    always left unresolved for the same reason — it's a role-wide stage, not
    tied to one specific person.

    Returns [(stage_key, approver_or_None), ...] — one or two entries.
    """
    from ..models import SEP_STAGE_BRANCH_ADMIN, SEP_STAGE_MANAGER

    if can_manage_team(employee):
        return [(SEP_STAGE_HR, employee.hr), (SEP_STAGE_BRANCH_ADMIN, None)]

    is_hr_tier = has_perm(employee, 'separation.approve')
    if is_hr_tier:
        return [(SEP_STAGE_BRANCH_ADMIN, None)]

    from apps.accounts.services_reporting_line import resolve_manager
    manager_approver = resolve_manager(employee)  # same answer as the directory, profile and leave
    return [(SEP_STAGE_MANAGER, manager_approver), (SEP_STAGE_HR, employee.hr)]


def _log(sep_request, user, message: str) -> None:
    SeparationActivity.objects.create(request=sep_request, actor=user, message=message)


class SeparationRequestListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        has_manage = _has_perm(request.user, 'separation.approve')
        scope      = request.query_params.get('scope', '')
        qs_base    = SeparationRequest.objects.select_related(
            'employee', 'employee__reporting_manager', 'employee__dotted_line_manager', 'created_by',
        ).prefetch_related('approval_stages')

        employee_id_param = request.query_params.get('employee_id')
        if employee_id_param:
            if not (_has_perm(request.user, 'employees.view') or has_manage):
                return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
            from apps.accounts.models import User
            from apps.accounts.views.shared import _employee_out_of_scope_strict
            target_employee = User.objects.filter(employee_id=employee_id_param).first()
            # Out-of-scope (other branch / not a direct report) is reported as not found, like every other employee record.
            if not target_employee or (target_employee.pk != request.user.pk and _employee_out_of_scope_strict(request.user, target_employee)):
                return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
            queryset = qs_base.filter(employee=target_employee)
        elif scope == 'team':
            # The approval queue. HR (separation.approve) sees its branch / direct-report scope; on top of that, anyone named
            # as a stage's approver sees that request even without the permission. A manager found from the org chart (not
            # the employee's "Reporting Manager" field) or an assigned HR on another branch could decide the stage but never
            # saw it listed. The queue never holds the person's own request (it used to answer with it for non-approvers).
            team_scope = _assigned_stage_filter(request.user)
            if has_manage:
                team_scope = team_scope | _approval_scope_filter(request.user)
            queryset = qs_base.filter(team_scope).distinct()
        else:
            queryset = qs_base.filter(employee=request.user)

        status_param = request.query_params.get('status')
        if status_param:
            queryset = queryset.filter(status__in=[s.strip() for s in status_param.split(',')])

        separation_type = request.query_params.get('separation_type')
        if separation_type:
            queryset = queryset.filter(separation_type=separation_type)

        queryset = queryset.order_by('-created_at')

        page_obj, paginator = paginate(queryset, request, default_page_size=20)
        serializer = SeparationRequestSerializer(page_obj.object_list, many=True, context={'request': request})
        return success('Separation requests retrieved.', paginated_data(paginator, page_obj, serializer.data))

    def post(self, request):
        target_employee = request.user
        employee_id      = (request.data.get('employee_id') or '').strip()
        if employee_id and employee_id != request.user.employee_id:
            if not _has_perm(request.user, 'employees.view'):
                return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
            from apps.accounts.models import User
            from apps.accounts.views.shared import _employee_out_of_scope_strict
            target_employee = User.objects.filter(employee_id=employee_id).first()
            # HRM-04: filing (e.g. a termination) for someone is limited to the filer's scope - their branch, or their
            # direct reports for a manager - not any employee in the company. Settings.edit admins stay unrestricted.
            if not target_employee or _employee_out_of_scope_strict(request.user, target_employee):
                return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)

        serializer = SeparationRequestCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        # Mirrors SeparationTypeListView's own filtering — the frontend
        # already hides HR-only types (Termination/Layoff/End of Contract/
        # Absconding/Death) from anyone filing for themselves, but that's
        # just what the dropdown shows; a raw request could still send one
        # directly, so it's enforced here too.
        can_pick_employee = _has_perm(request.user, 'employees.view') or _has_perm(request.user, 'settings.edit')
        if target_employee.id == request.user.id and not can_pick_employee:
            if serializer.validated_data['separation_type'] not in SEPARATION_SELF_SERVICE_TYPES:
                return error('That separation type is not available when filing for yourself.')

        if SeparationRequest.objects.filter(employee=target_employee, status__in=_ACTIVE_STATUSES).exists():
            return error('This employee already has an active separation request.')
        notice_note = set_notice(serializer.validated_data, target_employee, is_own_request=target_employee.id == request.user.id)

        with transaction.atomic():
            sep_request = SeparationRequest.objects.create(
                employee=target_employee,
                request_number=SeparationRequestNumberSequence.next_number(),
                created_by=request.user,
                **serializer.validated_data,
            )
            chain = _resolve_separation_chain(target_employee)
            SeparationApprovalStage.objects.bulk_create([
                SeparationApprovalStage(request=sep_request, stage=stage, sequence=i + 1, approver=approver)
                for i, (stage, approver) in enumerate(chain)
            ])
            SeparationClearance.objects.bulk_create([
                SeparationClearance(request=sep_request, clearance_type=clearance_type)
                for clearance_type, _label in SEP_CLEARANCE_TYPE_CHOICES
            ])
            _log(sep_request, request.user, f'Separation request submitted by {request.user.full_name}.')
            if notice_note:
                _log(sep_request, request.user, notice_note)

        logger.info(
            'Separation request %s created for %s by %s',
            sep_request.id, target_employee.email, request.user.email,
        )
        out = SeparationRequestSerializer(sep_request, context={'request': request})
        return success('Separation request submitted.', out.data, http_status=status.HTTP_201_CREATED)


class SeparationRequestDetailView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]

    def _get_object(self, request, request_id: str):
        try:
            sep_request = SeparationRequest.objects.select_related(
                'employee', 'employee__reporting_manager', 'created_by',
            ).prefetch_related('approval_stages').get(id=request_id)
        except SeparationRequest.DoesNotExist:
            return None, error('Separation request not found.', http_status=status.HTTP_404_NOT_FOUND)

        user    = request.user
        is_own  = sep_request.employee_id == user.id
        # A stage's named approver opens the request they decide (cancel / edit stay the employee's, reject needs their stage).
        can_see = (
            is_own or _has_perm(user, 'separation.approve') or _has_perm(user, 'employees.view')
            or _is_stage_approver(user, sep_request)
        )
        if not can_see:
            return None, error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        return sep_request, None

    def get(self, request, request_id: str):
        sep_request, err = self._get_object(request, request_id)
        if err:
            return err
        return success(
            'Separation request retrieved.',
            SeparationRequestSerializer(sep_request, context={'request': request}).data,
        )

    def patch(self, request, request_id: str):
        sep_request, err = self._get_object(request, request_id)
        if err:
            return err

        # Normalized (case/whitespace) rather than an exact-match default —
        # an unrecognized value (a typo, wrong casing like "Cancel", or a
        # client sending something else entirely) used to silently fall
        # through to the "update" branch below and return a fake success
        # with nothing actually changed, since a partial update with no
        # matching fields validates trivially. Now it 400s instead, so a
        # caller can tell the difference between "cancelled" and "nothing
        # happened". Omitting `action` entirely still means "update" — the
        # web app's own edit form never sends it (see SeparationFormModal.tsx).
        raw_action = request.data.get('action')
        action = 'update' if raw_action is None else str(raw_action).strip().lower()
        if action not in ('cancel', 'reject', 'update'):
            return error(
                f'Unrecognized action "{raw_action}" — expected "cancel", "reject", or "update".',
                http_status=status.HTTP_400_BAD_REQUEST,
            )
        editable_statuses = (SEP_PENDING, SEP_STAGE2_PENDING)

        if action == 'reject':
            # UAT-018 — the list view's quick "Reject" action used to hard-
            # DELETE the row (see the now-removed .delete() call below): no
            # reason captured, the row gone so it could never be viewed
            # again, and request_number (derived from Max() over surviving
            # rows) silently reused on the next request. This does what the
            # per-stage approval decision (SeparationApprovalStageActionView)
            # already does correctly — set status, keep the row, require a
            # reason — just reachable directly from the list without first
            # opening the detail page and finding the right approval stage.
            if sep_request.status not in editable_statuses:
                return error(f'This separation request is already {sep_request.status}.')
            # Same check the "Reject" button's own visibility already promises
            # (SeparationRequestSerializer.get_can_delete) — reused directly
            # rather than a cruder blanket permission check, so a user who
            # can't actually act on any pending stage can't reject just
            # because they hold separation.approve somewhere else.
            pending_stages = sep_request.approval_stages.filter(status=APPROVAL_PENDING)
            if not any(_stage_actionable(request.user, sep_request, s) for s in pending_stages):
                return error('You are not able to act on this separation request.', http_status=status.HTTP_403_FORBIDDEN)
            reason = (request.data.get('reason') or '').strip()
            if not reason:
                return error('A reason is required to reject a separation request.')
            sep_request.status = SEP_REJECTED
            sep_request.save(update_fields=['status', 'updated_at'])
            sep_request.approval_stages.filter(status=APPROVAL_PENDING).update(
                status=APPROVAL_REJECTED, approver=request.user, remarks=reason, actioned_at=timezone.now(),
            )
            _log(sep_request, request.user, f'Request rejected by {request.user.full_name} — "{reason}"')
            logger.info('Separation request %s rejected by %s', sep_request.id, request.user.email)
            return success(
                'Separation request rejected.',
                SeparationRequestSerializer(sep_request, context={'request': request}).data,
            )

        if action == 'cancel':
            if sep_request.employee_id != request.user.id:
                return error('Only the employee can cancel their own request.', http_status=status.HTTP_403_FORBIDDEN)
            if sep_request.status not in editable_statuses:
                return error('Only pending requests can be cancelled.')
            sep_request.status = 'cancelled'
            sep_request.save(update_fields=['status', 'updated_at'])
            _log(sep_request, request.user, f'Request cancelled by {request.user.full_name}.')
            logger.info('Separation request %s cancelled by %s', sep_request.id, request.user.email)
            return success(
                'Separation request cancelled.',
                SeparationRequestSerializer(sep_request, context={'request': request}).data,
            )

        # Default action ("update"): the employee edits their own still-open request.
        if sep_request.employee_id != request.user.id:
            return error('Only the employee can edit their own request.', http_status=status.HTTP_403_FORBIDDEN)
        if sep_request.status not in editable_statuses:
            return error('Only pending requests can be edited.')
        serializer = SeparationRequestCreateSerializer(sep_request, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        separation_type = serializer.validated_data.setdefault('separation_type', sep_request.separation_type)
        if sep_request.created_by_id == request.user.id or separation_type != sep_request.separation_type:
            set_notice(serializer.validated_data, sep_request.employee, is_own_request=True)
        else:   # HR filed it: the notice HR set is not the employee's to change
            serializer.validated_data.pop('notice_period_days', None)
        serializer.save()
        _log(sep_request, request.user, f'Request details updated by {request.user.full_name}.')
        logger.info('Separation request %s updated by %s', sep_request.id, request.user.email)
        return success(
            'Separation request updated.',
            SeparationRequestSerializer(sep_request, context={'request': request}).data,
        )

    def delete(self, request, request_id: str):
        if not _has_perm(request.user, 'separation.approve'):
            return error('Only HR can delete separation requests.', http_status=status.HTTP_403_FORBIDDEN)
        sep_request, err = self._get_object(request, request_id)
        if err:
            return err
        if sep_request.status == SEP_APPROVED:
            return error('Approved separation requests cannot be deleted.', http_status=status.HTTP_409_CONFLICT)
        sep_request.delete()
        logger.info('Separation request %s deleted by %s', request_id, request.user.email)
        return success('Separation request deleted.')
