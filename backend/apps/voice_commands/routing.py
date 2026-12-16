"""WebSocket routes of voice_commands (TEAM_CONTEXT plan Phase 2D). Mounted in config/asgi.py BEFORE the notifications
app's catch-all pattern. Both consumers refuse every connection unless VOICE_STREAMING_ENABLED is on."""
from django.urls import re_path

from apps.voice_commands.consumers_stt import VoiceSttConsumer
from apps.voice_commands.consumers_tts import VoiceTtsConsumer

websocket_urlpatterns = [
    re_path(r'^ws/voice/stt/$', VoiceSttConsumer.as_asgi()),
    re_path(r'^ws/voice/tts/$', VoiceTtsConsumer.as_asgi()),
]
