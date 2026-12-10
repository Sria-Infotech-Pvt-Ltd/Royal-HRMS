import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# Daphne reads HTTP through Twisted, which refuses a request with a bare "400 Bad Request" (empty body) before Django
# ever sees it when one header line is over 16 KB (MAX_LENGTH) or all headers add up to more than 16 KB
# (totalHeadersSize). Browsers send every cookie in one Cookie line, and a user with many permissions carries the full
# permission list three times in their cookies (access token, refresh token, aira_hrms_user): their requests went past
# the limit and every save on the live site failed with an empty 400. Raised here, before Daphne accepts connections,
# until the cookies are slimmed. Not under Daphne (no Twisted), nothing to do.
HEADER_LIMIT_BYTES = 64 * 1024
try:
    from twisted.web import http as _twisted_http
except ImportError:
    pass
else:
    _twisted_http.HTTPChannel.MAX_LENGTH = HEADER_LIMIT_BYTES
    _twisted_http.HTTPChannel.totalHeadersSize = HEADER_LIMIT_BYTES

# Must be created before importing anything that touches models/consumers —
# get_asgi_application() populates Django's app registry as a side effect.
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from apps.notifications.routing import websocket_urlpatterns  # noqa: E402
from apps.notifications.ws_auth import CookieJWTAuthMiddlewareStack  # noqa: E402
from apps.voice_commands.routing import websocket_urlpatterns as voice_websocket_urlpatterns  # noqa: E402

# Voice routes first: the notifications list ends with a catch-all that would otherwise swallow them.
application = ProtocolTypeRouter({
    'http': django_asgi_app,
    'websocket': CookieJWTAuthMiddlewareStack(URLRouter(voice_websocket_urlpatterns + websocket_urlpatterns)),
})
