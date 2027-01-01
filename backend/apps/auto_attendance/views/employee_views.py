"""Employee-facing Smart Geo endpoints (existing AIRA session authentication)."""
from datetime import date

from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.auto_attendance import serializers
from apps.auto_attendance.models import AutoCorrectionRequest, AutoDailySummary
from apps.auto_attendance.services import admin_ops, consent, daily_activation, day_detail, employee_state, geofence, recovery, reminders, rules
from apps.auto_attendance.services.config import FeatureUnavailable, require_feature_enabled, runtime_identity
from apps.auto_attendance.services.device_lifecycle import translate_feature_error
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.views.base import mapped, validated
from core.pagination import paginate, paginated_data
from apps.auto_attendance.services.client_ip import get_client_ip
from core.responses import success


class ConfigView(APIView):
    """GET config/ - everything the phone needs: state, geofence of the assigned branch, identifiers, reminder policy."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        try:
            require_feature_enabled()
            identity = runtime_identity()
        except FeatureUnavailable as exc:
            return success('Smart Geo Attendance is not available.', {'feature': exc.code})
        row = current_row(request.user.pk)
        if row is None or not row.is_enabled:
            return success('Smart Geo Attendance is not enabled for you.', {'feature': 'NOT_ENABLED'})
        try:
            version = geofence.current_version(row.monitoring_branch)
        except geofence.GeofenceNotConfigured:
            return success('The assigned branch has no geofence.', {'feature': 'BRANCH_GEOFENCE_NOT_CONFIGURED'})
        return success('Smart Geo Attendance configuration.', {
            'feature': 'ENABLED', 'mode': row.mode, 'employeeUid': str(request.user.pk), 'projectId': identity.project_id,
            'environment': identity.environment,
            'office': {'officeId': str(row.monitoring_branch_id), 'officeConfigVersion': version.pk, 'name': row.monitoring_branch.branch_name,
                       'latitude': float(version.latitude), 'longitude': float(version.longitude), 'radiusMeters': version.radius_meters,
                       'timezone': version.timezone},
            'reminders': reminders.reminder_policy(),
            'recovery': {'lookbackDays': rules.get('recovery_lookback_days')},
            'officialAttendanceNotice': employee_state.official_notice(row.mode), 'consent': consent.view(request.user),
        })


class ActivateView(APIView):
    """POST daily/activate/ - daily face verification bound to the registered device. Idempotent."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        data = validated(serializers.ActivateSerializer, request.data)
        capture = {key: data[key] for key in ('latitude', 'longitude', 'accuracy', 'face_embedding', 'liveness_passed', 'liveness_score', 'capture_session_id')}
        result = daily_activation.activate(
            request.user, challenge_id=data['challengeId'], fingerprint=data['fingerprint'], signature=data['signature'],
            capture=capture, ip_address=get_client_ip(request), is_secure=request.is_secure(),
        )
        return success('Daily attendance activated.', result)


class TodayView(APIView):
    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        return success('Smart attendance today.', employee_state.today_view(request.user))


def _date_param(request, name='date') -> date:
    try:
        return date.fromisoformat(request.query_params.get(name, ''))
    except ValueError:
        raise AutoApiError('INVALID_DATE', 'A date in YYYY-MM-DD format is required.', 400)


class TimelineView(APIView):
    """GET timeline/?date= - the employee's own evidence for a day (they may see their own data)."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        if getattr(request.user, 'viewed_by', None) is not None:
            # View-as: the raw location trail must not be readable through a colleague's borrowed session.
            raise AutoApiError('VIEW_AS_NOT_ALLOWED', 'Location evidence cannot be opened while viewing as an employee.', 403)
        day = _date_param(request)
        return success('Timeline.', {'workingDate': day.isoformat(), 'events': admin_ops.evidence_rows(request.user, day)})


class DayView(APIView):
    """GET day/?date= - the employee's own day: first in, last out, every period inside and outside, times in and out."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        day = _date_param(request)
        return success('Day.', day_detail.build(request.user, day))


class SummariesView(APIView):
    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        queryset = AutoDailySummary.objects.filter(employee=request.user).order_by('-working_date')
        page, paginator = paginate(queryset, request)
        rows = [{'workingDate': s.working_date.isoformat(), **employee_state._summary_brief(s)} for s in page]
        return success('Summaries.', paginated_data(paginator, page, rows))


class RecoveryView(APIView):
    """GET/POST recovery/ - the employee's own recovery requests."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        data = validated(serializers.RecoverySerializer, request.data)
        row = recovery.create_request(request.user, working_date=data['workingDate'], kind=data['kind'], payload=data['payload'], reason=data['reason'])
        return success('Recovery request submitted.', recovery.request_view(row), http_status=201)

    @mapped
    def get(self, request):
        queryset = AutoCorrectionRequest.objects.filter(employee=request.user).order_by('-created_at')
        page, paginator = paginate(queryset, request)
        return success('Recovery requests.', paginated_data(paginator, page, [recovery.request_view(r) for r in page]))


class RecoveryCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request, request_id):
        return success('Request cancelled.', recovery.request_view(recovery.cancel_request(request.user, request_id)))


class RecoveryApprovalsView(APIView):
    """GET recovery/approvals/ - requests waiting on the signed-in approver (their own L1/L2 assignments)."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        from django.db.models import Q

        queryset = AutoCorrectionRequest.objects.filter(
            Q(status='pending', l1_approver=request.user) | Q(status='l2_pending', l2_approver=request.user),
        ).order_by('created_at')
        page, paginator = paginate(queryset, request)
        return success('Requests awaiting you.', paginated_data(paginator, page, [recovery.request_view(r) for r in page]))


class RecoveryDecisionView(APIView):
    """POST recovery/<id>/decision/ - approve or reject at your stage. Approval only appends a Smart Geo overlay."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request, request_id):
        data = validated(serializers.DecisionSerializer, request.data)
        row = recovery.decide(request_id, request.user, approve=data['approve'], remarks=data.get('remarks', ''),
                              basis_revision=data.get('basisRevision'), ip_address=get_client_ip(request))
        return success('Decision recorded.', recovery.request_view(row))
