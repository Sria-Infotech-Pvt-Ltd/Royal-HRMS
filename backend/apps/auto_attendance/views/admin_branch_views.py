"""HR views by branch: the branch list, a branch's employees with their Smart Geo and phone state, and the bulk on/off."""
from rest_framework.permissions import IsAuthenticated

from apps.auto_attendance import serializers
from apps.auto_attendance.services import admin_branch_ops
from apps.auto_attendance.services.client_ip import get_client_ip
from apps.auto_attendance.views.admin_views import AdminAPIView
from apps.auto_attendance.views.base import mapped, validated
from core.pagination import paginate, paginated_data
from core.responses import success


class AdminBranchesView(AdminAPIView):
    """GET admin/branches/ - the branches this manager may switch Smart Geo on in."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        self.require_manage(request)
        return success('Branches.', {'branches': admin_branch_ops.branch_rows(request.user)})


class AdminBranchEmployeesView(AdminAPIView):
    """GET admin/branches/<id>/employees/?search=&page= - everyone who works in the branch, enabled or not."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request, branch_id):
        self.require_manage(request)
        branch = admin_branch_ops.branch_in_scope(request.user, branch_id)
        queryset = admin_branch_ops.employee_queryset(branch, request.query_params.get('search', ''))
        page, paginator = paginate(queryset, request)
        return success('Employees.', paginated_data(paginator, page, admin_branch_ops.employee_rows(list(page))))


class AdminBranchBulkEligibilityView(AdminAPIView):
    """POST admin/branches/<id>/eligibility/bulk/ - switch the chosen employees of this branch on or off."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request, branch_id):
        self.require_manage(request)
        branch = admin_branch_ops.branch_in_scope(request.user, branch_id)
        data = validated(serializers.BulkEligibilitySerializer, request.data)
        result = admin_branch_ops.bulk_set(
            request.user, branch, [str(item) for item in data['employeeIds']], data['isEnabled'], data['reason'], get_client_ip(request),
            send_codes=data['sendCodes'],
        )
        return success('Smart Geo updated for the chosen employees.', result)
