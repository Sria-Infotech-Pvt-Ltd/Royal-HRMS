"""LIVE mode administration endpoints. Changing a switch or an employee's mode is for all-branch managers only; the reads are scoped."""
from apps.auto_attendance import serializers
from apps.auto_attendance.services import live_admin
from apps.auto_attendance.services.client_ip import get_client_ip
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import scope_branch_id
from apps.auto_attendance.views.admin_views import AdminAPIView
from apps.auto_attendance.views.base import mapped, validated
from apps.auto_attendance.views.employee_views import _date_param
from core.pagination import paginate, paginated_data
from core.responses import success


class LiveAdminView(AdminAPIView):
    def require_all_branches(self, request):
        self.require_manage(request)
        if scope_branch_id(request.user) is not None:
            raise AutoApiError('NOT_AUTHORIZED', 'Only an all-branches manager can change LIVE mode.', 403)


class LiveSettingsView(LiveAdminView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        return success('LIVE mode settings.', live_admin.settings_view())

    @mapped
    def put(self, request):
        self.require_all_branches(request)
        data = dict(validated(serializers.LiveSettingsSerializer, request.data))
        return success('LIVE mode settings updated.', live_admin.update_settings(request.user, data, get_client_ip(request)))


class LiveEmployeeModeView(LiveAdminView):
    @mapped
    def put(self, request, employee_id):
        self.require_all_branches(request)
        employee = self.employee_in_scope(request, employee_id)
        data = validated(serializers.LiveModeSerializer, request.data)
        row = live_admin.set_live_mode(request.user, employee, mode=data['mode'], reason=data['reason'], ip_address=get_client_ip(request))
        return success('Mode updated.', {'employeeId': str(employee.pk), 'mode': row.mode})


class LivePilotView(LiveAdminView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        page, paginator = paginate(live_admin.pilot_queryset(scope_branch_id(request.user)), request)
        rows = [{'employeeId': str(r.employee_id), 'name': r.employee.full_name, 'branchId': r.monitoring_branch_id, 'since': r.effective_from} for r in page]
        return success('Employees on LIVE mode.', paginated_data(paginator, page, rows))


class LiveDriftView(LiveAdminView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        page, paginator = paginate(live_admin.drift_queryset(scope_branch_id(request.user)), request)
        return success('Official punches that differ from the automatic summary.', paginated_data(paginator, page, [live_admin.drift_row(link) for link in page]))


class LiveParityView(LiveAdminView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        report = live_admin.parity_report(_date_param(request, 'from'), _date_param(request, 'to'), scope_branch_id(request.user))
        rows = report.pop('rows')
        page, paginator = paginate(rows, request)
        return success('Parity report.', {**report, 'rowsPage': paginated_data(paginator, page, list(page))})


class LiveHeldView(LiveAdminView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        page, paginator = paginate(live_admin.held_queryset(scope_branch_id(request.user)), request)
        return success('Days held for review (verified automatic presence, no official record).', paginated_data(paginator, page, [live_admin.held_row(s) for s in page]))


class LiveWrittenView(LiveAdminView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        queryset = live_admin.written_queryset(_date_param(request, 'from'), _date_param(request, 'to'), scope_branch_id(request.user))
        page, paginator = paginate(queryset, request)
        return success('Official punches written by LIVE mode.', paginated_data(paginator, page, [live_admin.written_row(link) for link in page]))


class LiveStopView(LiveAdminView):
    @mapped
    def post(self, request):
        self.require_all_branches(request)
        data = validated(serializers.ReasonSerializer, request.data)
        return success('LIVE mode stopped. No new official punches will be written.', live_admin.stop_live(request.user, data['reason'], get_client_ip(request)))
