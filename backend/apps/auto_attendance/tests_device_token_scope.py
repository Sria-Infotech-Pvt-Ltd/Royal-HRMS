"""A device token may only ever reach events/ingest/. Two guards: a scan of every route, and a live attempt on the Smart Geo employee APIs."""
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIClient

from apps.auto_attendance.services.device_tokens import DeviceTokenAuthentication
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase

ONLY_DEVICE_TOKEN_VIEW = 'IngestView'


def _view_classes(patterns):
    """Every view class reachable from the root URL configuration."""
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _view_classes(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            view_class = getattr(pattern.callback, 'cls', None) or getattr(pattern.callback, 'view_class', None)
            if view_class is not None:
                yield view_class


class DeviceTokenScopeTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()

    def test_only_the_ingest_view_accepts_a_device_token(self):
        accepting = {view.__name__ for view in _view_classes(get_resolver().url_patterns)
                     if any(issubclass(auth, DeviceTokenAuthentication) for auth in getattr(view, 'authentication_classes', ()))}
        self.assertEqual(accepting, {ONLY_DEVICE_TOKEN_VIEW})

    def test_a_device_token_is_refused_on_the_other_smart_geo_employee_apis(self):
        client = APIClient()
        header = {'HTTP_AUTHORIZATION': f'AiraDevice {self.token()}'}
        for path in ('config/', 'today/', 'timeline/?date=2026-12-20', 'day/?date=2026-12-20', 'summaries/', 'consent/', 'recovery/', 'device/status/'):
            self.assertIn(client.get(BASE + path, **header).status_code, (401, 403), path)
        for path in ('daily/activate/', 'push/token/', 'consent/withdraw/', 'recovery/', 'device/request-code/'):
            self.assertIn(client.post(BASE + path, {}, format='json', **header).status_code, (401, 403), path)
        self.assertIn(client.delete(BASE + 'push/token/', **header).status_code, (401, 403))

    def test_a_device_token_is_refused_on_the_hr_apis(self):
        client = APIClient()
        header = {'HTTP_AUTHORIZATION': f'AiraDevice {self.token()}'}
        for path in ('admin/settings/', 'admin/employees/', f'admin/employees/{self.user.pk}/day/?date=2026-12-20', f'admin/employees/{self.user.pk}/evidence/?date=2026-12-20'):
            self.assertIn(client.get(BASE + path, **header).status_code, (401, 403), path)
