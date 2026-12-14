"""Push backup endpoints: the phone registers its push address (employee session); administrators see how it is going."""
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.auto_attendance import serializers
from apps.auto_attendance.models import AutoPushLog, AutoPushToken, EmployeeAutoEligibility
from apps.auto_attendance.services import push_sender, push_tokens, rules
from apps.auto_attendance.services.scope import scope_branch_id
from apps.auto_attendance.views.admin_views import AdminAPIView
from apps.auto_attendance.views.base import mapped, validated
from core.responses import success


class PushTokenView(APIView):
    """POST push/token/ {token} registers or replaces the phone's push address; DELETE push/token/ forgets it. The token is never returned."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        data = validated(serializers.PushTokenSerializer, request.data)
        push_tokens.register(request.user, data['token'])
        return success('Push address saved.', {'registered': True})

    @mapped
    def delete(self, request):
        push_tokens.forget([request.user.pk])
        return success('Push address removed.', {'registered': False})


class AdminPushView(AdminAPIView):
    """GET admin/push/ - is push configured and on, and how many employees can be reached (scoped to the manager's branch)."""

    @mapped
    def get(self, request):
        self.require_manage(request)
        rows = EmployeeAutoEligibility.objects.filter(effective_to__isnull=True, is_enabled=True)
        branch_id = scope_branch_id(request.user)
        if branch_id is not None:
            rows = rows.filter(monitoring_branch_id=branch_id)
        employees = rows.values_list('employee_id', flat=True)
        today = timezone.localdate()
        logs = AutoPushLog.objects.filter(employee_id__in=employees, working_date=today)
        with_token = AutoPushToken.objects.filter(employee_id__in=employees).count()
        return success('Push reminders.', {
            'configured': push_sender.get_sender() is not None, 'enabled': bool(rules.get('push_reminders_enabled')),
            'enabledEmployees': len(employees), 'withPushAddress': with_token, 'withoutPushAddress': len(employees) - with_token,
            'sentToday': logs.filter(outcome='sent').count(), 'failedToday': logs.filter(outcome='failed').count(),
            'removedInvalidToday': logs.filter(outcome='invalid_token').count(),
        })
