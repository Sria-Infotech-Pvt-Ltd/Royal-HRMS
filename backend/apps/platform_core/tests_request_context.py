"""RequestContextMiddleware must run natively in both modes. As a sync-only middleware it made Django switch event loop ->
thread -> event loop on every ASGI request, which deadlocked the whole Daphne server once a cancelled request's thread was
joined from the event loop (15 Dec 2026)."""
from __future__ import annotations

from asgiref.sync import iscoroutinefunction
from django.core.handlers.asgi import ASGIHandler
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from apps.platform_core.request_context import RequestContextMiddleware, get_context


class RequestContextMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get('/', HTTP_X_REQUEST_ID='req-123', HTTP_USER_AGENT='probe', REMOTE_ADDR='10.0.0.7')
        self.seen = {}

    def _record(self):
        context = get_context()
        self.seen = {'request_id': context.request_id, 'ip': context.ip_address, 'agent': context.user_agent}
        return HttpResponse('ok')

    def test_sync_mode_sets_and_resets_the_context(self):
        middleware = RequestContextMiddleware(lambda request: self._record())
        self.assertFalse(iscoroutinefunction(middleware))
        response = middleware(self.request)
        self.assertEqual(response['X-Request-ID'], 'req-123')
        self.assertEqual(self.seen, {'request_id': 'req-123', 'ip': '10.0.0.7', 'agent': 'probe'})
        self.assertEqual(get_context().request_id, '')

    async def test_async_mode_awaits_without_leaving_the_event_loop(self):
        async def get_response(request):
            return self._record()

        middleware = RequestContextMiddleware(get_response)
        self.assertTrue(iscoroutinefunction(middleware))
        response = await middleware(self.request)
        self.assertEqual(response['X-Request-ID'], 'req-123')
        self.assertEqual(self.seen, {'request_id': 'req-123', 'ip': '10.0.0.7', 'agent': 'probe'})
        self.assertEqual(get_context().request_id, '')

    @override_settings(DEBUG=True)
    def test_the_asgi_middleware_chain_is_never_switched_between_sync_and_async(self):
        # Django logs "... handler adapted for middleware ..." at DEBUG whenever it has to wrap a middleware in
        # async_to_sync / sync_to_async; the deadlocking chain logged one for RequestContextMiddleware.
        with self.assertNoLogs('django.request', level='DEBUG'):
            ASGIHandler()
