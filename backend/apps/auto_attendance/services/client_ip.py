"""The client address used for rate limits and audit rows of the Smart Geo endpoints.

The leftmost X-Forwarded-For entry is whatever the caller chose to send, so it is never trusted. Behind N trusted reverse
proxies, each proxy appends the address it saw, so the real client is the Nth entry from the RIGHT. N defaults to 1 (a single
reverse proxy, as in this project's deployment) and can be changed with the AUTO_ATTENDANCE_TRUSTED_PROXIES setting.
"""
from django.conf import settings


def get_client_ip(request) -> str:
    proxies = max(0, int(getattr(settings, 'AUTO_ATTENDANCE_TRUSTED_PROXIES', 1)))
    forwarded = [part.strip() for part in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',') if part.strip()]
    if proxies and len(forwarded) >= proxies:
        return forwarded[-proxies]
    return request.META.get('REMOTE_ADDR') or '0.0.0.0'
