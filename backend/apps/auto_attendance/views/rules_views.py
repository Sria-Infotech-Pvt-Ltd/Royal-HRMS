"""Smart Geo rules (limits, windows, tolerances, notice texts). Everyone with manage can read; only all-branch managers can change."""
from apps.auto_attendance import serializers
from apps.auto_attendance.services import rules
from apps.auto_attendance.services.client_ip import get_client_ip
from apps.auto_attendance.views.base import mapped, validated
from apps.auto_attendance.views.live_views import LiveAdminView
from core.responses import success


class RulesView(LiveAdminView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        return success('Smart Geo rules.', rules.rules_view())

    @mapped
    def put(self, request):
        self.require_all_branches(request)
        data = validated(serializers.RulesUpdateSerializer, request.data)
        return success('Smart Geo rules updated.', rules.update_rules(request.user, dict(data['rules']), get_client_ip(request)))
