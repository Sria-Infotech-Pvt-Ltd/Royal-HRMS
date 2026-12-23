"""GET/PATCH notifications/settings/catalog/: the Notifications settings page is drawn from this, not from a fixed list."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.responses import error, get_client_ip, success

from . import notification_switches as registry


class NotificationSettingsCatalogView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success('Notification switches retrieved.', registry.catalog_for(request.user))

    def patch(self, request):
        body = request.data if isinstance(request.data, dict) else {}
        changes, options = body.get('changes', []), body.get('options', [])
        if not isinstance(changes, list) or not isinstance(options, list) or not all(isinstance(i, dict) for i in [*changes, *options]):
            return error('changes and options must be lists of objects.')
        try:
            registry.apply_changes(request.user, changes, options, get_client_ip(request))
        except registry.SwitchError as exc:
            return error(exc.message, data={'switch': exc.key}, http_status=exc.http_status)
        return success('Notification settings updated.', registry.catalog_for(request.user))
