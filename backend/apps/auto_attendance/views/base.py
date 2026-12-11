"""Shared view plumbing: error mapping to the AIRA envelope and the device-only permission."""
from functools import wraps

from rest_framework.permissions import BasePermission
from rest_framework.views import APIView

from apps.auto_attendance.services.device_tokens import DeviceIdentity
from apps.auto_attendance.services.errors import AutoApiError
from core.responses import error, first_error


def mapped(method):
    """Turn AutoApiError raised inside a view method into the standard error envelope."""

    @wraps(method)
    def wrapper(self, request, *args, **kwargs):
        try:
            return method(self, request, *args, **kwargs)
        except AutoApiError as exc:
            response = error(exc.message, data=exc.payload(), http_status=exc.http_status)
            if exc.code == 'RATE_LIMITED':
                response['Retry-After'] = str(exc.extra.get('retry_after_seconds', 300))
            return response

    return wrapper


def validated(serializer_class, data):
    serializer = serializer_class(data=data)
    if not serializer.is_valid():
        raise AutoApiError('INVALID_REQUEST', first_error(serializer.errors), 400, extra={'fields': serializer.errors})
    return serializer.validated_data


class IsDeviceIdentity(BasePermission):
    """Only a request authenticated by DeviceTokenAuthentication. No HRMS permission is ever evaluated for it."""

    def has_permission(self, request, view) -> bool:
        return isinstance(request.user, DeviceIdentity)


class DeviceOnlyAPIView(APIView):
    """Base for endpoints reachable ONLY with a device token. Authentication failures use the device error codes."""

    permission_classes = [IsDeviceIdentity]
    throttle_classes: list = []

    def handle_exception(self, exc):
        from rest_framework import exceptions

        if isinstance(exc, (exceptions.AuthenticationFailed, exceptions.NotAuthenticated)):
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            code = str(detail.get('code', 'DEVICE_TOKEN_INVALID'))
            if isinstance(detail.get('code'), list):
                code = 'DEVICE_TOKEN_INVALID'
            retryable = code in ('DEVICE_TOKEN_EXPIRED',)
            return error('Device credential rejected.', data={'code': code, 'retryable': retryable}, http_status=401)
        if isinstance(exc, exceptions.PermissionDenied):
            return error('Device credential rejected.', data={'code': 'DEVICE_TOKEN_INVALID', 'retryable': False}, http_status=403)
        return super().handle_exception(exc)
