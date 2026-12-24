"""Smart Geo Attendance History endpoints (employee: own data; admin: same data, same scope rules as the day/summaries views)."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.auto_attendance.services import history
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import day_in_scope, scope_branch_id
from apps.auto_attendance.views.admin_views import AdminAPIView
from apps.auto_attendance.views.base import mapped
from core.responses import success


def _month_params(request) -> tuple[int, int]:
    return history.parse_month(request.query_params.get('year'), request.query_params.get('month'))


class HistoryDayView(APIView):
    """GET history/day/?date=YYYY-MM-DD - the signed-in employee's own Smart Geo day: arrival, departure, breaks, net time, events."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        return success('Attendance history.', history.build_day(request.user, history.parse_day(request.query_params.get('date'))))


class HistoryMonthView(APIView):
    """GET history/month/?year=&month= - the employee's own days with data in a month, plus month totals."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        year, month = _month_params(request)
        return success('Attendance history.', history.build_month(request.user, year, month))


class HistoryEventsView(APIView):
    """GET history/events/?date= - chronological sanitized events of the employee's own day (no locations, no device data)."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        day = history.build_day(request.user, history.parse_day(request.query_params.get('date')))
        return success('Attendance events.', {'date': day['date'], 'timezone': day['timezone'], 'events': day['events']})


class AdminHistoryDayView(AdminAPIView):
    """GET admin/employees/<id>/history/day/?date= - same data as the employee sees; needs auto_attendance.manage inside scope."""

    @mapped
    def get(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        day = history.parse_day(request.query_params.get('date'))
        if not day_in_scope(request.user, employee.pk, day):
            raise AutoApiError('NOT_FOUND', 'Employee not found.', 404)  # recorded at a branch outside this admin's scope
        return success('Attendance history.', history.build_day(employee, day))


class AdminHistoryMonthView(AdminAPIView):
    """GET admin/employees/<id>/history/month/?year=&month= - days recorded at branches inside the admin's scope only."""

    @mapped
    def get(self, request, employee_id):
        employee = self.employee_in_scope(request, employee_id)
        year, month = _month_params(request)
        return success('Attendance history.', history.build_month(employee, year, month, branch_id=scope_branch_id(request.user)))
