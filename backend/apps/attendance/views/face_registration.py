"""
Face Registration views.

Single-approver workflow: a reviewer needs facial_recognition.approve AND must be in the request's scope — the
employee's assigned HR, else (no assigned HR who can approve) anyone with the permission on the employee's branch;
a superuser sees everything, and nobody reviews their own request. See services_face_approval.py, which the pending
list, the review endpoint and the submission notification all share.

Endpoints:
  POST  /api/attendance/face-registration/         — Employee submits embedding for approval
  GET   /api/attendance/face-registration/me/      — Employee's own latest request status
  GET   /api/attendance/face-registration/pending/  — HR/admin queue of pending requests
  PATCH /api/attendance/face-registration/<uuid:pk>/review/ — Approve/reject

HR-initiated registration (picker/register/status-by-employee, for HR
capturing a face in person on someone else's behalf) lives in
face_registration_hr.py — split out to keep this file under the 300-line
convention; it reuses _has_perm/_resolve_branch from here.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import RequiresSecureTransport, has_perm as _has_perm
from core.responses import error, first_error, success

from apps.attendance.models import (
    FACE_RECOGNITION_MODEL_VERSION,
    FaceRegistrationRequest,
)
from apps.attendance.serializers_face_registration import (
    registration_extras,
    FaceRegistrationDecisionSerializer,
    FaceRegistrationReadSerializer,
    FaceRegistrationSubmitSerializer,
)
from apps.attendance.models import AttendanceFaceVerificationRules as FaceRules
from apps.attendance.services_face_approval import can_review, notify_approvers_of_submission, visible_to
from apps.attendance.services_face_matching import activate_registration, is_face_verification_mandatory
from apps.attendance.services_face_notice import notice_needed_for
from apps.attendance.services_face_policy import guidance, registration_mode
from apps.attendance.views.face_notice import outdated_consent_response

_FEATURE_DISABLED_MESSAGE = (
    'Face ID verification is currently disabled. Contact your administrator to use this feature.'
)

logger = logging.getLogger(__name__)


def _resolve_branch(user):
    branch_name = getattr(user, 'branch', None)
    if not branch_name:
        return None
    from apps.branch.models import Branch
    return Branch.objects.filter(branch_name__iexact=branch_name).first()


class FaceRegistrationSubmitView(APIView):
    """
    POST /api/attendance/face-registration/

    Any authenticated employee submits their own face embedding for
    approval — no special permission needed to submit, only to approve.
    """

    permission_classes = [IsAuthenticated, RequiresSecureTransport]

    def post(self, request: Request) -> Response:
        if not is_face_verification_mandatory():
            return error(_FEATURE_DISABLED_MESSAGE, http_status=status.HTTP_403_FORBIDDEN)

        mode = registration_mode()
        if mode == FaceRules.MODE_HR_IN_PERSON:
            return error(guidance(request.user)['message'], http_status=status.HTTP_403_FORBIDDEN)

        serializer = FaceRegistrationSubmitSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                first_error(serializer.errors),
                data=serializer.errors,
                http_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        data = serializer.validated_data
        outdated = outdated_consent_response(data['consent_text_version'])
        if outdated:
            return outdated   # shown the older notice while the server face check is on: read the new one first

        # The client's own multi-frame liveness/motion check already ran
        # before this request was ever sent (see useFaceLivenessCapture) —
        # there is no path through the normal UI that submits with this
        # False. A request that does is either a bug in that client or one
        # bypassing it entirely; either way there is no reason to accept a
        # self-reported liveness failure. (This does not, and cannot on its
        # own, stop a client from simply lying and always sending True —
        # that would need server-side frame analysis, which this endpoint
        # deliberately never receives; see the "never a raw image" note on
        # FaceRegistrationSubmitSerializer.)
        if not data['liveness_passed']:
            return error(
                'Liveness check did not pass. Please try again in good lighting, facing the camera directly.',
                http_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # One pending request per employee at a time — otherwise repeatedly
        # clicking "Register Again" while HR hasn't yet reviewed the first
        # one (most likely during onboarding) floods the approval queue with
        # duplicates that only the newest is ever reachable to act on from
        # the employee's own side.
        if FaceRegistrationRequest.objects.filter(
            employee=request.user, status=FaceRegistrationRequest.STATUS_PENDING,
        ).exists():
            return error(
                'You already have a face registration request awaiting approval. '
                'Please wait for it to be reviewed before submitting another.',
                http_status=status.HTTP_409_CONFLICT,
            )

        # consent_acknowledged is validated True-or-reject by the serializer; the
        # timestamp is stamped here, server-side — never taken from the client —
        # so the recorded consent moment can't be backdated. The version is the
        # notice the browser displayed (a known version, current enough - above).
        face_request = FaceRegistrationRequest.objects.create(
            employee=request.user,
            branch=_resolve_branch(request.user),
            face_embedding=data['face_embedding'],
            embedding_model_version=FACE_RECOGNITION_MODEL_VERSION,
            liveness_passed=data['liveness_passed'],
            liveness_score=data.get('liveness_score'),
            consent_given_at=timezone.now(),
            consent_text_version=data['consent_text_version'],  # what the browser displayed (validated)
            capture_frame_count=data.get('capture_frame_count'),
            capture_variance=data.get('capture_variance'),
            **registration_extras(data),
        )
        logger.info('Face registration submitted by %s', request.user.pk)

        if mode == FaceRules.MODE_SELF_SERVICE:
            # No approval step in this mode: the employee's own registration is active straight away.
            with transaction.atomic():
                face_request.status = FaceRegistrationRequest.STATUS_APPROVED
                face_request.approved_at = timezone.now()
                face_request.notes = 'Self-service registration (no approval step in this mode).'
                face_request.save(update_fields=['status', 'approved_at', 'notes', 'updated_at'])
                activate_registration(face_request)
            return success(
                'Face ID registered. You can use it right away.',
                FaceRegistrationReadSerializer(face_request, context={'request': request}).data,
                http_status=status.HTTP_201_CREATED,
            )

        notify_approvers_of_submission(face_request)
        return success(
            'Face registration request submitted for approval.',
            FaceRegistrationReadSerializer(face_request, context={'request': request}).data,
            http_status=status.HTTP_201_CREATED,
        )


class FaceRegistrationMyStatusView(APIView):
    """
    GET /api/attendance/face-registration/me/

    The caller's own latest face registration request, any status — lets the
    web clock-in flow (useClockWidget.ts) know whether it must run the face
    capture step before punching (status == 'approved').
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        latest = (
            FaceRegistrationRequest.objects
            .filter(employee=request.user)
            .order_by('-created_at')
            .first()
        )
        if not latest:
            return success('No face registration found.', None)
        return success(
            'Face registration status retrieved.',
            FaceRegistrationReadSerializer(latest, context={'request': request}).data,
        )


class FaceRegistrationPendingListView(APIView):
    """
    GET /api/attendance/face-registration/pending/

    The reviewer's own queue — gated by facial_recognition.approve and limited to the requests that reviewer may act on
    (see services_face_approval). ?assigned_to_me=1 narrows it to employees whose assigned HR is the reviewer.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        if not _has_perm(request.user, 'facial_recognition.approve'):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)

        assigned_only = request.query_params.get('assigned_to_me') in ('1', 'true')
        queryset = (
            visible_to(request.user, assigned_to_me_only=assigned_only)
            .filter(status=FaceRegistrationRequest.STATUS_PENDING)
            .select_related('employee', 'approved_by', 'branch')
            .order_by('-created_at')
        )
        page_obj, paginator = paginate(queryset, request)
        serializer = FaceRegistrationReadSerializer(page_obj.object_list, many=True, context={'request': request})
        return success(
            f'{paginator.count} pending face registration request(s) found.',
            paginated_data(paginator, page_obj, serializer.data),
        )


class FaceRegistrationReviewView(APIView):
    """
    PATCH /api/attendance/face-registration/<uuid:pk>/review/

    Approve or reject a pending face registration request.
    """

    permission_classes = [IsAuthenticated]

    def patch(self, request: Request, pk) -> Response:
        if not _has_perm(request.user, 'facial_recognition.approve'):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)

        try:
            face_request = FaceRegistrationRequest.objects.select_related('employee').get(pk=pk)
        except FaceRegistrationRequest.DoesNotExist:
            return error('Face registration request not found.', http_status=status.HTTP_404_NOT_FOUND)

        if face_request.employee_id == request.user.id:
            return error(
                'You cannot approve or reject your own face registration request.',
                http_status=status.HTTP_403_FORBIDDEN,
            )
        if not can_review(request.user, face_request):
            # Outside this reviewer's scope: indistinguishable from a request that does not exist.
            return error('Face registration request not found.', http_status=status.HTTP_404_NOT_FOUND)
        if face_request.status != FaceRegistrationRequest.STATUS_PENDING:
            return error(
                f'Request is already {face_request.status}. Only pending requests can be actioned.',
                http_status=status.HTTP_409_CONFLICT,
            )

        serializer = FaceRegistrationDecisionSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        data = serializer.validated_data
        face_request.status      = data['status']
        face_request.approved_by = request.user
        face_request.approved_at = timezone.now()
        if data.get('notes'):
            face_request.notes = data['notes']

        with transaction.atomic():
            face_request.save(update_fields=['status', 'approved_by', 'approved_at', 'notes', 'updated_at'])
            if data['status'] == FaceRegistrationRequest.STATUS_APPROVED:
                activate_registration(face_request)

        logger.info('Face registration %s %s by %s', pk, data['status'], request.user.email)

        # No signal covers this model (a direct, single-approver review action), so tell the employee here:
        # an in-app notification plus an email. Without it a rejected employee has no way to find out.
        from apps.notifications.signals import _notify, _send_lifecycle_email
        employee = face_request.employee
        employee_name = employee.full_name or employee.email
        if data['status'] == FaceRegistrationRequest.STATUS_APPROVED:
            _notify(employee, 'Face ID Registration Approved',
                    'Your Face ID registration has been approved. You can now use it to punch in and out.',
                    'face_registration_status', 'facial_recognition', str(pk))
            _send_lifecycle_email(employee, 'face_registration_approved', {'employee_name': employee_name})
        else:
            _notify(employee, 'Face ID Registration Rejected',
                    'Your Face ID registration was rejected. Please try registering again.',
                    'face_registration_status', 'facial_recognition', str(pk))
            _send_lifecycle_email(employee, 'face_registration_rejected', {
                'employee_name': employee_name,
                'notes':         face_request.notes or 'No additional details provided.',
            })

        return success(
            f"Face registration request {data['status']}.",
            FaceRegistrationReadSerializer(face_request, context={'request': request}).data,
        )


class FaceVerificationStatusView(APIView):
    """
    GET /api/attendance/face-verification/status/

    Exposes the org-wide face ID toggle (AttendanceFaceVerificationRules,
    configured on the Attendance Settings page) to every authenticated
    employee — not gated behind settings.view, since every employee's own
    Profile page and clock-in flow need to know whether the feature is on
    to render "Register your face" vs. "Contact admin to use this feature".
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        info = guidance(request.user)
        # One-tap updated notice (services_face_notice): the punch flow learns from this answer it already loads
        # whether to show the v3 notice before the camera. No query while the server face check is off.
        info['server_check_notice_needed'] = bool(info.get('requires_face_to_punch')) and notice_needed_for(request.user)
        return success('Face verification status retrieved.', info)
