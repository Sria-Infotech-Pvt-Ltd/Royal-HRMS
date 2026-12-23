"""Consent (employee) and consent / retention reporting (administrator)."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.employee_order import employee_id_order
from apps.auto_attendance import serializers
from apps.auto_attendance.models import EmployeeAutoEligibility
from apps.auto_attendance.services import consent, retention
from apps.auto_attendance.services.client_ip import get_client_ip
from apps.auto_attendance.services.scope import scope_branch_id
from apps.auto_attendance.views.admin_views import AdminAPIView
from apps.auto_attendance.views.base import mapped, validated
from core.pagination import paginate, paginated_data
from core.responses import success


class ConsentView(APIView):
    """GET consent/ shows the state; POST consent/ {textVersion} accepts the current wording."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        return success('Location consent.', consent.view(request.user))

    @mapped
    def post(self, request):
        data = validated(serializers.ConsentSerializer, request.data)
        return success('Consent recorded.', consent.grant(request.user, data['textVersion'], get_client_ip(request)))


class ConsentWithdrawView(APIView):
    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        return success('Consent withdrawn. New location data is no longer collected.', consent.withdraw(request.user, get_client_ip(request)))


class AdminConsentView(AdminAPIView):
    """GET admin/consent/ - enabled employees and their consent state, for rollout (scoped to the manager's branch)."""

    @mapped
    def get(self, request):
        self.require_manage(request)
        rows = EmployeeAutoEligibility.objects.filter(effective_to__isnull=True, is_enabled=True).select_related('employee')
        branch_id = scope_branch_id(request.user)
        if branch_id is not None:
            rows = rows.filter(monitoring_branch_id=branch_id)
        page, paginator = paginate(rows.order_by(*employee_id_order('employee')), request)
        data = [
            {'employeeId': str(row.employee_id), 'name': row.employee.full_name, 'branchId': row.monitoring_branch_id,
             'state': consent.state_of(consent.latest(row.employee))}
            for row in page
        ]
        return success('Consent by employee.', paginated_data(paginator, page, data))


class AdminRetentionView(AdminAPIView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        return success('Retention preview.', retention.preview(scope_branch_id(request.user)))
