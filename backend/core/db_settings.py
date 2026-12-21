"""
Database connection settings.

Connection lifetime, in every environment: 0, so each request closes its connection when it ends. The app is served through
ASGI (Daphne), where every request runs in a thread of its own, so a connection kept open "for reuse" is never reused. It
stays open, idle, until Python's garbage collector happens to free it. Measured with this project's Django (5.1) on 11 Dec
2026: 30 requests through Django's ASGI handler at CONN_MAX_AGE=60 left 20 connections open; at 0, none. On the production
server such idle connections filled PostgreSQL's 100-connection limit, which the other apps there share, and new connections
were refused ("Database is temporarily unavailable"). The close_old_connections() calls in apps/notifications/ws_auth.py and
config/celery.py only close a connection older than CONN_MAX_AGE, so they rely on 0 as well. DB_CONN_MAX_AGE in the
environment still overrides it; only a server that does not run through ASGI gains anything from a longer lifetime.

Local DEBUG tuning (connect timeout, TCP keepalives, health checks) is a no-op unless `debug` is true. The local dev server
talks to a remote Neon database over the public internet, where a stalled connect has to be bounded.

Kept as pure functions (no Django import) so both rules are unit-tested (core/tests_db_settings.py).
"""
from __future__ import annotations

# Close each connection when its request ends (see the module docstring for why, with the measurement).
DEFAULT_CONN_MAX_AGE_SECONDS = 0

# libpq connection parameters applied in DEBUG only.
#  connect_timeout  — give up on one address after this long instead of the OS default (~20 s+ on Windows), so a stalled
#                     link fails inside the browser's 15 s request window and libpq can try the next address (IPv4/IPv6).
#  keepalives*      — the OS sends TCP probes on an idle connection and drops it as dead after
#                     idle + interval * count = 30 + 10 * 3 = 60 s, instead of waiting forever on a half-open socket.
LOCAL_DEBUG_CONNECT_TIMEOUT_SECONDS = 10
LOCAL_DEBUG_KEEPALIVE_OPTIONS = {
    'keepalives': 1,
    'keepalives_idle': 30,
    'keepalives_interval': 10,
    'keepalives_count': 3,
}


def default_conn_max_age() -> int:
    """How long a connection may be kept open when DB_CONN_MAX_AGE is not set: 0 (closed at the end of every request) in
    every environment, local, UAT and production alike. An explicit DB_CONN_MAX_AGE in the environment always wins."""
    return DEFAULT_CONN_MAX_AGE_SECONDS


def apply_local_debug_options(options: dict, *, debug: bool) -> dict:
    """Add the DEBUG-only libpq options to a DATABASES[...]['OPTIONS'] dict (in place) and return it.

    Uses setdefault, so anything already set (for example by the DATABASE_URL query string) is left alone."""
    if not debug:
        return options
    options.setdefault('connect_timeout', LOCAL_DEBUG_CONNECT_TIMEOUT_SECONDS)
    for name, value in LOCAL_DEBUG_KEEPALIVE_OPTIONS.items():
        options.setdefault(name, value)
    return options


def health_checks_enabled(debug: bool, conn_max_age: int) -> bool:
    """CONN_HEALTH_CHECKS pings a kept-open connection before reusing it. It only matters when connections are kept open
    (conn_max_age > 0, i.e. someone set DB_CONN_MAX_AGE locally), so it is switched on then, and only in DEBUG."""
    return bool(debug and conn_max_age > 0)
