"""Administrator endpoints. Permission AND scope are enforced here on the server, never only in the UI."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.employee_order import employee_id_order
from apps.accounts.models import User
from apps.auto_attendance import serializers
from apps.auto_attendance.models import AutoCorrection, AutoDailySummary, AutoRejectedEvent, EmployeeAutoEligibility
from apps.auto_attendance.services import admin_ops, audit, corrections, day_detail, device_lifecycle, enrollment_email
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import can_manage, can_view_evidence, covers_employee, day_in_scope, scope_branch_id
from apps.auto_attendance.views.base import mapped, validated
from apps.auto_attendance.views.employee_views import _date_param
from apps.branch.models import Branch
from core.pagination import paginate, paginated_data
from apps.auto_attendance.services.client_ip import get_client_ip
from core.responses import success
from django.utils import timezone


class AdminAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def employee_in_scope(self, request, employee_id) -> User:
        employee = User.objects.filter(pk=employee_id).first()
        if not can_manage(request.user) or employee is None or not covers_employee(request.user, employee):
            raise AutoApiError('NOT_FOUND', 'Employee not found.', 404)  # same answer for missing and out-of-scope
        return employee

    def employee_in_scope_not_self(self, request, employee_id) -> User:
        """As employee_in_scope, but a manager may not act on their own record (codes, phones): ask another manager."""
        employee = self.employee_in_scope(request, employee_id)
        if employee.pk == request.user.pk:
            raise AutoApiError('SELF_CHANGE_NOT_ALLOWED', 'You cannot do this for yourself. Ask another manager.', 403)
        return employee

    def require_manage(self, request):
        if not can_manage(request.user):
            raise AutoApiError('NOT_AUTHORIZED', 'You do not have permission for this.', 403)


class AdminSettingsView(AdminAPIView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        from apps.auto_attendance.models import AutoAttendanceSettings
        return success('Settings.', admin_ops.settings_view(AutoAttendanceSettings.load()))

    @mapped
    def put(self, request):
        self.require_manage(request)
        if scope_branch_id(request.user) is not None:  # installation-wide switch and policy: not for a branch-limited manager
            raise AutoApiError('NOT_AUTHORIZED', 'Only an all-branches manager can change these settings.', 403)
        data = dict(validated(serializers.AdminSettingsSerializer, request.data))
        if 'isEnabled' in data:
            data['is_enabled'] = data.pop('isEnabled')
        return success('Settings updated.', admin_ops.update_settings(request.user, data, get_client_ip(request)))


class AdminPendingView(AdminAPIView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        queryset = admin_ops.pending_queryset(request.user, timezone.localdate()).order_by('first_observed_at')
        page, paginator = paginate(queryset, request)
        return success('Pending verification.', paginated_data(paginator, page, [admin_ops.pending_row(s) for s in page]))


class AdminEmployeesView(AdminAPIView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        queryset = EmployeeAutoEligibility.objects.filter(effective_to__isnull=True).select_related('employee').order_by(*employee_id_order('employee'))
        branch_id = scope_branch_id(request.user)
        if branch_id is not None:
            queryset = queryset.filter(monitoring_branch_id=branch_id)
        page, paginator = paginate(queryset, request)
        rows = [{'employeeId': str(r.employee_id), 'name': r.employee.full_name, 'isEnabled': r.is_enabled, 'mode': r.mode,
                 'branchId': r.monitoring_branch_id, 'since': r.effective_from} for r in page]
        return success('Eligible employees.', paginated_data(paginator, page, rows))


class AdminEligibilityView(AdminAPIView):
    @mapped
    def put(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        data = validated(serializers.EligibilitySerializer, request.data)
        branch = Branch.objects.filter(pk=data['branchId']).first()
        if branch is None:
            raise AutoApiError('NOT_FOUND', 'Branch not found.', 404)
        row = admin_ops.set_employee(request.user, employee, is_enabled=data['isEnabled'], branch=branch, reason=data['reason'], ip_address=get_client_ip(request))
        return success('Eligibility updated.', {'employeeId': str(employee.pk), 'isEnabled': row.is_enabled, 'branchId': row.monitoring_branch_id, 'mode': row.mode})


class AdminDeviceView(AdminAPIView):
    @mapped
    def get(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        registry = device_lifecycle.get_registry(employee)
        periods = [{'fingerprint': d.fingerprint[:12], 'registeredAt': d.registered_at, 'revokedAt': d.revoked_at, 'reason': d.revoke_reason}
                   for d in registry.devices.order_by('-registered_at')[:50]]
        return success('Device.', {**device_lifecycle.status_view(registry), 'history': periods})


class AdminOpenEnrollmentView(AdminAPIView):
    @mapped
    def post(self, request, employee_id):
        employee = self.employee_in_scope_not_self(request, employee_id)
        data = validated(serializers.OpenEnrollmentSerializer, request.data)
        result = device_lifecycle.open_enrollment(employee, request.user, window_hours=data.get('windowHours'), reason=data.get('reason', ''), ip_address=get_client_ip(request))
        if data.get('sendEmail'):
            result['emailStatus'] = enrollment_email.send_enrollment_code_email(
                employee, request.user, result['enrollmentCode'], result['enrollmentExpiresAt'],
            )
            audit.record(request.user, 'auto_attendance_enrollment_emailed', object_id=employee.pk,
                         changes={'email_status': result['emailStatus']}, ip_address=get_client_ip(request))
        response = success('Enrollment opened. Share the code with the employee out of band; it is shown once.', result)
        response['Cache-Control'] = 'no-store'
        return response


class AdminRevokeView(AdminAPIView):
    @mapped
    def post(self, request, employee_id):
        employee = self.employee_in_scope_not_self(request, employee_id)
        data = validated(serializers.ReasonSerializer, request.data)
        return success('Device revoked.', device_lifecycle.revoke(employee, request.user, reason=data['reason'], ip_address=get_client_ip(request)))


class AdminSummariesView(AdminAPIView):
    @mapped
    def get(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        from apps.auto_attendance.views.employee_views import employee_state
        summaries = AutoDailySummary.objects.filter(employee=employee)
        if scope_branch_id(request.user) is not None:  # a day belongs to the branch it was recorded at
            summaries = summaries.filter(branch_id=scope_branch_id(request.user))
        page, paginator = paginate(summaries.order_by('-working_date'), request)
        rows = [{'workingDate': s.working_date.isoformat(), **employee_state._summary_brief(s)} for s in page]
        return success('Summaries.', paginated_data(paginator, page, rows))


class AdminDayView(AdminAPIView):
    """GET employees/<id>/day/?date= - one day in plain terms (times in/out, periods). No coordinates: needs only the manage permission."""

    @mapped
    def get(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        day = _date_param(request)
        if not day_in_scope(request.user, employee.pk, day):
            raise AutoApiError('NOT_FOUND', 'Employee not found.', 404)  # the day was recorded at a branch outside this admin's scope
        return success('Day.', day_detail.build(employee, day))


class AdminEvidenceView(AdminAPIView):
    """GET employees/<id>/evidence/?date= - RAW evidence with precise locations: needs auto_attendance.view_evidence."""

    @mapped
    def get(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        if not can_view_evidence(request.user):
            raise AutoApiError('NOT_AUTHORIZED', 'You do not have permission to view raw evidence.', 403)
        if getattr(request.user, 'viewed_by', None) is not None:
            raise AutoApiError('VIEW_AS_NOT_ALLOWED', 'Location evidence cannot be opened while viewing as an employee.', 403)
        day = _date_param(request)
        audit.record(request.user, 'auto_attendance_evidence_viewed', object_id=employee.pk,
                     changes={'working_date': day.isoformat()}, ip_address=get_client_ip(request))
        return success('Evidence.', {'workingDate': day.isoformat(), 'events': admin_ops.evidence_rows(employee, day, branch_id=scope_branch_id(request.user)),
                                     'revision': corrections.current_revision(employee.pk, day)})


class AdminReverseCorrectionView(AdminAPIView):
    @mapped
    def post(self, request, correction_id):
        self.require_manage(request)
        original = AutoCorrection.objects.select_related('employee').filter(pk=correction_id).first()
        if original is None or not covers_employee(request.user, original.employee) or not day_in_scope(request.user, original.employee_id, original.working_date):
            raise AutoApiError('NOT_FOUND', 'Correction not found.', 404)
        data = validated(serializers.ReverseSerializer, request.data)
        row = corrections.reverse_correction(correction_id, by=request.user, reason=data['reason'], ip_address=get_client_ip(request))
        return success('Correction reversed.', {'id': str(row.pk), 'reverses': str(original.pk)})


class AdminDirectCorrectionView(AdminAPIView):
    @mapped
    def post(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        data = validated(serializers.DirectCorrectionSerializer, request.data)
        row = admin_ops.direct_correction(
            request.user, employee, working_date=data['workingDate'], kind=data['kind'], payload=data['payload'], reason=data['reason'],
            basis_revision=data['basisRevision'], ip_address=get_client_ip(request),
        )
        return success('Correction recorded.', {'id': str(row.pk), 'revision': corrections.current_revision(employee.pk, data['workingDate'])})


class AdminRejectionsView(AdminAPIView):
    """GET employees/<id>/rejections/ - why a device's events were refused (codes only, no locations)."""

    @mapped
    def get(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        page, paginator = paginate(AutoRejectedEvent.objects.filter(employee=employee).order_by('-last_seen_at'), request)
        return success('Rejected events.', paginated_data(paginator, page, admin_ops.rejection_rows(page)))
