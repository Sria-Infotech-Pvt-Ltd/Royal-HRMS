"""POST events/ingest/ - signed event batches from the native worker (device token only)."""
from apps.auto_attendance.services import device_gate, ingest_service
from apps.auto_attendance.services.device_tokens import DeviceTokenAuthentication
from apps.auto_attendance.views.base import DeviceOnlyAPIView, mapped
from core.responses import success


class IngestView(DeviceOnlyAPIView):
    authentication_classes = [DeviceTokenAuthentication]

    @mapped
    def post(self, request):
        _registry, device, employee = device_gate.authorize_claims(request.auth)  # live check on EVERY request
        return success('Events processed.', ingest_service.ingest_events(employee, device, request.data))
