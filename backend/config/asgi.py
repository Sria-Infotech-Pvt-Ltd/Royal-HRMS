import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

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
