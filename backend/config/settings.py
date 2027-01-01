import sys
import environ
from pathlib import Path
from datetime import timedelta
from celery.schedules import crontab

if sys.platform == 'win32':
    # Windows consoles default stdout/stderr to the legacy cp1252 codepage,
    # which can't encode characters like '→' or '—' used in log messages —
    # that crashes logging.StreamHandler.emit() with UnicodeEncodeError.
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, 'reconfigure'):
            _stream.reconfigure(encoding='utf-8', errors='backslashreplace')

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent

env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / '.env')

SECRET_KEY = env('SECRET_KEY')
DEBUG = env('DEBUG')

# Field-level encryption for PII (bank account number, IFSC, PAN, UAN, Aadhaar
# name) — see core/encrypted_fields.py. FIELD_INDEX_HMAC_KEY is a separate key
# used only for deterministic blind-index hashing (exact-match lookups on
# encrypted fields, e.g. PAN duplicate detection) — never for encryption.
FIELD_ENCRYPTION_KEY = env('FIELD_ENCRYPTION_KEY')
FIELD_INDEX_HMAC_KEY = env('FIELD_INDEX_HMAC_KEY')
# Snapshotted separately from DEBUG, at the SAME .env-derived value, because
# Django's test runner force-overrides the live settings.DEBUG attribute to
# False for every `manage.py test` run — documented, intentional Django
# behaviour (so debug-only code paths, e.g. verbose error pages, never mask a
# production bug) — which makes DEBUG unusable as a "not a real production
# deployment" signal from inside a test. Checks that must still behave like
# local dev even under `manage.py test` — core.permissions.
# RequiresSecureTransport and services_face_matching's TLS precondition,
# both gating on an inherently HTTP-only local/test environment rather than
# genuinely wanting to enforce HTTPS in CI — read this instead of DEBUG.
IS_LOCAL_OR_TEST_ENV = DEBUG
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=[])

INSTALLED_APPS = [
    'daphne',                      # first: replaces runserver with an ASGI-aware one
    'channels',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',

    'apps.platform_core',
    'apps.accounts',
    'apps.branch',
    'apps.announcements',
    'apps.recruitment',
    'apps.hrms',
    'apps.attendance',
    'apps.auto_attendance',
    'apps.assessments',
    'apps.notifications',
    'apps.dashboard',
    'apps.payroll',
    'apps.voice_commands',
    'apps.performance',
    'apps.global_search',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'apps.platform_core.request_context.RequestContextMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# ─── Database ────────────────────────────────────────────────────────────────
# PostgreSQL only (Neon in every environment). The app relies on Postgres features — e.g. the ExclusionConstraints on
# Placement that stop one person holding two seats / one seat having two holders — so there is no other supported
# database. DATABASE_URL is required; Django's tests create their own separate `test_*` database on the same server.
DATABASES = {'default': env.db('DATABASE_URL')}
if DATABASES['default'].get('ENGINE') != 'django.db.backends.postgresql':
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured('DATABASE_URL must be a postgresql:// URL (this app supports PostgreSQL only).')
from core.db_settings import apply_local_debug_options, default_conn_max_age, health_checks_enabled  # noqa: E402

# 0 in every environment: each request closes its connection when it ends. Under ASGI (Daphne) a kept-open connection is
# never reused and piles up until garbage collection (core/db_settings.py). DB_CONN_MAX_AGE in the environment overrides it.
DATABASES['default']['CONN_MAX_AGE'] = env.int('DB_CONN_MAX_AGE', default=default_conn_max_age())
# Several people/sessions share one Neon server, and the shared `test_neondb` is often mid-migration for someone else.
# TEST_DB_SUFFIX=<name> runs the tests on a private `test_neondb_<name>` database instead (use with --keepdb to reuse it).
if env('TEST_DB_SUFFIX', default=''):
    DATABASES['default']['TEST'] = {'NAME': f"test_neondb_{env('TEST_DB_SUFFIX')}"}
# Neon (and any managed cloud Postgres) requires sslmode to be forwarded to
# psycopg2 — but a local PostgreSQL server (e.g. pgAdmin) almost never has
# SSL configured, so hardcoding 'require' here would break local setups.
# DB_SSL_MODE lets both be served by the same settings file: leave unset
# (defaults to 'require') for Neon/cloud, or set DB_SSL_MODE=disable in
# .env when pointing DATABASE_URL at a local server. Only applied as a
# default — a sslmode already present in DATABASE_URL's query string wins.
if DATABASES['default'].get('ENGINE') == 'django.db.backends.postgresql':
    DATABASES['default'].setdefault('OPTIONS', {})
    DATABASES['default']['OPTIONS'].setdefault('sslmode', env('DB_SSL_MODE', default='require'))
    # Local DEBUG only (a no-op when DEBUG is False): bound a stalled connect and detect dead sockets. See core/db_settings.py.
    apply_local_debug_options(DATABASES['default']['OPTIONS'], debug=DEBUG)
    if health_checks_enabled(DEBUG, DATABASES['default']['CONN_MAX_AGE']):
        DATABASES['default']['CONN_HEALTH_CHECKS'] = True

AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

APPEND_SLASH = False

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL  = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ─── ImageKit (all FileField / ImageField uploads) ────────────────────────────
IMAGEKIT_PUBLIC_KEY   = env('IMAGEKIT_PUBLIC_KEY')
IMAGEKIT_PRIVATE_KEY  = env('IMAGEKIT_PRIVATE_KEY')
IMAGEKIT_URL_ENDPOINT = env('IMAGEKIT_URL_ENDPOINT').rstrip('/')

# ─── Sarvam AI (voice_commands LLM fallback + Hindi STT) ─────────────────────
# Server-side only — never exposed to the frontend, never a NEXT_PUBLIC_ var.
# Empty by default so a missing key fails soft (see apps.voice_commands.
# sarvam_client) rather than crashing settings import in environments that
# haven't added it yet.
SARVAM_API_KEY = env('SARVAM_API_KEY', default='')

# ─── Voice assistant: tool calling + streaming (TEAM_CONTEXT plan Phase 2, Dec 2026) ─────────────────────────────────
# Both are switched in the app (Settings -> Voice assistant; apps/voice_commands/assistant_switches.py), default OFF.
# These variables are the SERVER OVERRIDE: unset (default) = the in-app switch decides; any value wins over the app
# (e.g. VOICE_TOOL_PLANNER=off / VOICE_STREAMING_ENABLED=False = emergency off).
#   VOICE_TOOL_PLANNER   off | shadow | on
#     shadow - the AI planner runs beside the rule engine after each command and only LOGS which tool it would have
#              picked (VoiceAssistantEvent); it never executes anything and never changes the answer.
#     on     - for seats holding voice.assistant_tools only: the planner answers what the rule engine cannot (and
#              sentences with several requests). Changes are proposed and run only after the person confirms.
#   VOICE_STREAMING_ENABLED  live speech-to-text / text-to-speech over WebSockets (ws/voice/stt/, ws/voice/tts/).
VOICE_TOOL_PLANNER = env('VOICE_TOOL_PLANNER', default='')
VOICE_STREAMING_ENABLED = env('VOICE_STREAMING_ENABLED', default='')
# AI voice-assistant metrics rows (VoiceAssistantEvent) are deleted automatically after this many days (daily beat task
# 'purge-old-voice-assistant-events'). Their AuditLog rows are kept.
VOICE_ASSISTANT_EVENT_RETENTION_DAYS = env.int('VOICE_ASSISTANT_EVENT_RETENTION_DAYS', default=90)

# Django 5.1+ dropped the automatic DEFAULT_FILE_STORAGE/STATICFILES_STORAGE
# -> STORAGES translation shim (deprecated since 4.2) — STORAGES is now the
# only setting Django itself reads for FileField/ImageField.storage and
# collectstatic. Setting the legacy names as real module-level settings
# instead of (or alongside) STORAGES silently sends every upload to the
# built-in local-disk DefaultStorage instead, since Django never applies
# them; kept as underscore-prefixed names here rather than the real
# DEFAULT_FILE_STORAGE/STATICFILES_STORAGE settings for the same reason.
_DEFAULT_FILE_STORAGE_BACKEND = 'core.storage.ImageKitStorage'
_STATICFILES_STORAGE_BACKEND  = 'django.contrib.staticfiles.storage.StaticFilesStorage'

STORAGES = {
    'default': {
        'BACKEND': _DEFAULT_FILE_STORAGE_BACKEND,
    },
    'staticfiles': {
        'BACKEND': _STATICFILES_STORAGE_BACKEND,
    },
}

# ─── Cache ───────────────────────────────────────────────────────────────────
# rediss:// (SSL) requires ssl_cert_reqs; append it when the URL uses that scheme.
# redis-py only accepts the lowercase strings "none"/"optional"/"required" here,
# not the ssl.CERT_REQUIRED constant name.
def _with_ssl_cert_reqs(url: str) -> str:
    if url.startswith('rediss://') and 'ssl_cert_reqs' not in url:
        sep = '&' if '?' in url else '?'
        url = f'{url}{sep}ssl_cert_reqs=required'
    return url

_REDIS_URL = _with_ssl_cert_reqs(env('REDIS_URL', default=''))

if _REDIS_URL:
    CACHES = {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': _REDIS_URL,
            'OPTIONS': {
                'CLIENT_CLASS': 'django_redis.client.DefaultClient',
                'SOCKET_CONNECT_TIMEOUT': 5,
                'SOCKET_TIMEOUT': 5,
                # Every custom cache service in core/cache_service.py already
                # wraps cache.get/set in try/except and falls back to the DB
                # on failure — cache is meant to be an optimization, never a
                # hard dependency. DRF's built-in throttle classes don't
                # follow that pattern; they hit the cache raw, so without
                # this a Redis outage/misconfiguration 500s every throttled
                # endpoint (e.g. login) instead of just degrading (throttling
                # silently no-ops) like the rest of the app already does.
                'IGNORE_EXCEPTIONS': True,
            },
            'KEY_PREFIX': 'hrms',
        }
    }
    # Logs a WARNING (via the django_redis.cache logger) each time
    # IGNORE_EXCEPTIONS above swallows a Redis error, so an outage stays
    # visible in the logs instead of failing completely silently.
    DJANGO_REDIS_LOG_IGNORED_EXCEPTIONS = True
    # Local development only: when the local Redis is not running, stop
    # retrying it for a short time so each cache call falls back to the
    # database immediately instead of waiting ~2 s (Windows) per call.
    # Production (DEBUG=False) keeps the standard redis-py connection.
    if DEBUG and _REDIS_URL.startswith('redis://'):
        from core.redis_connection import FailFastRedisConnection
        CACHES['default']['OPTIONS']['CONNECTION_POOL_KWARGS'] = {
            'connection_class': FailFastRedisConnection,
        }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        }
    }

# ─── Channels (WebSocket notifications) ──────────────────────────────────────
# Mirrors the CACHES fallback above: real Redis when REDIS_URL is configured,
# otherwise the in-memory layer. Like LocMemCache, that only works within a
# single process — fine for `runserver`, not multiple gunicorn/daphne workers
# in production, where REDIS_URL must be set.
if _REDIS_URL:
    CHANNEL_LAYERS = {
        'default': {
            # Same layer, but a Redis read timeout while waiting for a message is retried instead of crashing the WebSocket and
            # logging a traceback each time (see core/channel_layer.py).
            'BACKEND': 'core.channel_layer.ResilientRedisChannelLayer',
            'CONFIG': {'hosts': [_REDIS_URL]},
        }
    }
else:
    CHANNEL_LAYERS = {
        'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'},
    }

# ─── Celery ──────────────────────────────────────────────────────────────────
# Broker: reuse the same Redis URL used by the cache layer.
def _celery_redis_url(default: str) -> str:
    return _with_ssl_cert_reqs(env('REDIS_URL', default=default))

if _REDIS_URL:
    CELERY_BROKER_URL        = _celery_redis_url('redis://localhost:6379/1')
    CELERY_RESULT_BACKEND    = _celery_redis_url('redis://localhost:6379/1')
    CELERY_TASK_ALWAYS_EAGER = False
else:
    # No Redis configured at all (e.g. local dev with no Docker/WSL/native
    # Redis) — mirrors the CACHES/CHANNEL_LAYERS fallback above, which this
    # block previously didn't: it used to default to 'redis://localhost:6379/1'
    # unconditionally, so every .apply_async()/.delay() call (e.g.
    # apps/recruitment/views.py's interview-scheduled email dispatch) tried
    # and failed to reach a broker that was never configured, producing a
    # kombu.exceptions.OperationalError on every call. ALWAYS_EAGER runs
    # tasks synchronously in-process instead — safe here since no
    # @shared_task in this codebase depends on true async/fire-and-forget
    # semantics for correctness (they're all fetch-record-and-send-email /
    # compute-and-save style). EAGER_PROPAGATES=True keeps failures visible
    # to the same try/except that already wraps every apply_async() call
    # site, matching today's real-broker error-logging behavior.
    CELERY_BROKER_URL            = 'memory://'
    CELERY_RESULT_BACKEND        = 'cache+memory://'
    CELERY_TASK_ALWAYS_EAGER     = True
    CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TIMEZONE          = 'Asia/Kolkata'
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_SERIALIZER   = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_ACCEPT_CONTENT    = ['json']

CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Caps how long a single broker connection attempt can hang when Redis is
# unreachable. Without this, a dead/unreachable broker leaves request-path
# task dispatch (.delay()/.apply_async() calls made during a view) blocked
# on OS-level TCP timeouts far longer than any frontend request timeout.
CELERY_BROKER_TRANSPORT_OPTIONS = {
    'socket_connect_timeout': 0.2,
    'socket_timeout': 0.2,
}

# broker_connection_max_retries governs *acquiring* a broker connection
# (separate from the per-call `retry=` flag, which only governs retrying
# the publish once a connection exists) and backs off with a 1s sleep
# between attempts by default — that backoff, not the socket timeout
# above, is what actually blocked request-path dispatch calls for several
# seconds when the broker was unreachable. 0 is treated as falsy by
# Kombu's retry_over_time and falls back to its default retry count, so
# use 1 (the smallest value that actually takes effect: one retry, one
# 1s backoff sleep) to bound a dead broker to a single retry.
CELERY_BROKER_CONNECTION_MAX_RETRIES = 1

# Who decides a request when the person's own approver is missing, first to last. Names: reporting_manager,
# reporting_approver, branch_hr, company_admin. Override with APPROVER_FALLBACK_ORDER=a,b,c in the environment.
APPROVER_FALLBACK_ORDER = env.list('APPROVER_FALLBACK_ORDER', default=['reporting_manager', 'reporting_approver', 'branch_hr', 'company_admin'])

# Separation: the person who raised a request may not approve, clear or finalise it. Off-switch for a team too small to
# separate the roles; while it is on, each such step is still recorded as a `separation_self_approval_override` audit entry.
SEPARATION_ALLOW_REQUESTER_APPROVAL = env.bool('SEPARATION_ALLOW_REQUESTER_APPROVAL', default=False)

# Hire-wizard drafts untouched for this many days are discarded by the daily expire-stale-hire-drafts task.
HIRE_DRAFT_EXPIRY_DAYS = env.int('HIRE_DRAFT_EXPIRY_DAYS', default=30)

# Starting values for every new hire, changeable per employee (services_employment_defaults). One month is shown as "30 days".
DEFAULT_PROBATION_PERIOD_MONTHS = env.int('DEFAULT_PROBATION_PERIOD_MONTHS', default=1)
DEFAULT_NOTICE_PERIOD_DAYS = env.int('DEFAULT_NOTICE_PERIOD_DAYS', default=60)
# Notice while on probation. Both numbers are only the start: Settings holds the company's own (services_notice_period).
PROBATION_NOTICE_PERIOD_DAYS = env.int('PROBATION_NOTICE_PERIOD_DAYS', default=30)

# Work-from-home clock-in radius, in metres, around the approved request's saved point. A point captured on the device (gps) is
# precise; one looked up from a typed address is approximate, so it gets the larger radius.
WFH_GPS_RADIUS_M = env.int('WFH_GPS_RADIUS_M', default=200)
WFH_ADDRESS_RADIUS_M = env.int('WFH_ADDRESS_RADIUS_M', default=500)

# Project Budget & Tracking tool — used only for the "My Projects" fallback pull when we hold no rows for an employee.
# Blank means the fallback is switched off (the push webhook still works).
PROJECT_BUDGET_API_BASE_URL = env('PROJECT_BUDGET_API_BASE_URL', default='')
PROJECT_BUDGET_API_KEY      = env('PROJECT_BUDGET_API_KEY', default='')
# When an employee is assigned a new project, end their still-open assignments on other projects the day before it
# starts. Skipped for assignments that carry an allocation %. Turn off if the business wants concurrent open-ended work.
PROJECT_ASSIGNMENT_AUTO_CLOSE_OPEN_ENDED = env.bool('PROJECT_ASSIGNMENT_AUTO_CLOSE_OPEN_ENDED', default=True)

# Smart Geo Attendance. These three identifiers are bound into every device-signed event and challenge, so they must
# match the Flutter app build exactly. They are deliberately EMPTY by default: until all three are configured the
# feature refuses to enrol devices or ingest events (see apps/auto_attendance/services/config.py). Never reuse the
# prototype's Firebase identifiers.
AUTO_ATTENDANCE_PROJECT_ID = env('AUTO_ATTENDANCE_PROJECT_ID', default='')
AUTO_ATTENDANCE_ENVIRONMENT = env('AUTO_ATTENDANCE_ENVIRONMENT', default='')   # 'production' | 'emulator'
AUTO_ATTENDANCE_APP_ID = env('AUTO_ATTENDANCE_APP_ID', default='')
# The device-token endpoint returns a token in the JSON body (a CLAUDE.md exception). Off until security approves it.
AUTO_ATTENDANCE_DEVICE_TOKEN_ENABLED = env.bool('AUTO_ATTENDANCE_DEVICE_TOKEN_ENABLED', default=False)
# Push backup for the face-verification reminder (Firebase Cloud Messaging). Both are EMPTY by default, which means no push is
# ever attempted. The credentials value is the PATH of a service-account key file kept outside the repository; never the key itself.
AUTO_ATTENDANCE_FCM_PROJECT_ID = env('AUTO_ATTENDANCE_FCM_PROJECT_ID', default='')
AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE = env('AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE', default='')

CELERY_BEAT_SCHEDULE = {
    # Fridays 15:00 IST - reminds employees whose timesheet for this week is still not submitted (once per person per week).
    'timesheet-employee-reminder': {
        'task':     'apps.attendance.tasks.send_timesheet_employee_reminders',
        'schedule': crontab(day_of_week='fri', hour=15, minute=0),
    },
    # Mondays 10:00 IST - tells each employee whose timesheet for LAST week was never submitted that it is overdue (once per person per week).
    'timesheet-overdue-reminder': {
        'task':     'apps.attendance.tasks.send_timesheet_overdue_reminders',
        'schedule': crontab(day_of_week='mon', hour=10, minute=0),
    },
    # Mondays 09:30 IST - tells each approver how many submitted timesheets are waiting for them (once per approver per day).
    'timesheet-approver-reminder': {
        'task':     'apps.attendance.tasks.send_timesheet_approver_reminders',
        'schedule': crontab(day_of_week='mon', hour=9, minute=30),
    },
    # Every 30 minutes — safety net for missed Project Budgeting pushes: pulls all employee assignments and re-applies
    # them. Does nothing unless PROJECT_BUDGET_API_BASE_URL / PROJECT_BUDGET_API_KEY are set.
    'reconcile-project-assignments': {
        'task':     'apps.hrms.tasks.reconcile_project_assignments',
        'schedule': 1800.0,  # seconds
    },
    # Runs daily at 02:10 IST — discards hire drafts nobody has touched for HIRE_DRAFT_EXPIRY_DAYS and releases their
    # reserved employee numbers. Drafts that merely look like an existing employee are NOT touched here (see the
    # cleanup_hire_drafts command, where a person approves the list).
    'expire-stale-hire-drafts': {
        'task':     'apps.accounts.tasks.expire_stale_hire_drafts',
        'schedule': crontab(hour=2, minute=10),
    },
    # Every minute — publishes scheduled announcements whose publish time has come, through the same idempotent publish service as
    # the Publish button (apps.announcements.services_publish), so nobody is notified twice.
    'publish-due-announcements': {
        'task':     'apps.announcements.tasks.publish_due_announcements',
        'schedule': 60.0,  # seconds
    },
    # Runs every 5 minutes — detects employees past shift_end + grace with no clock-out.
    'check-missing-clockouts': {
        'task':     'apps.attendance.tasks.check_missing_clockouts',
        'schedule': 300.0,  # seconds
    },
    # Runs every 5 minutes — once the clock-in reminder time (default 10:00, on the default punch policy) has passed, emails
    # each person who is expected today and has not clocked in (never people on leave, weekly offs, holidays).
    'check-missing-clockins': {
        'task':     'apps.attendance.tasks.check_missing_clockins',
        'schedule': 300.0,  # seconds
    },
    # Runs once daily at 09:00 IST — fires absence alerts for employees absent N+ consecutive days.
    'check-absence-alerts': {
        'task':     'apps.attendance.tasks.check_absence_alerts',
        'schedule': crontab(hour=9, minute=0),
    },
    # Runs after midnight, when yesterday's workday is closed. Existing
    # punches, leave, corrections, and reviewed records are not overwritten.
    'finalize-daily-attendance': {
        'task':     'apps.attendance.tasks.finalize_daily_attendance',
        'schedule': crontab(hour=0, minute=30),
    },
    # Smart Geo Attendance (isolated SHADOW feature; no-ops while it is disabled / has no data). The reconcile job is the
    # safety net that recovers aggregation work after a crashed worker or a lost message.
    'auto-attendance-reconcile': {
        'task':     'apps.auto_attendance.tasks.reconcile_aggregation',
        'schedule': crontab(minute='*/5'),
    },
    'auto-attendance-escalate-pending': {
        'task':     'apps.auto_attendance.tasks.escalate_pending_verifications',
        'schedule': crontab(minute='*/5'),
    },
    # LIVE bridge (design only until the owner enables it): a no-op unless both the feature and the LIVE switch are on.
    'auto-attendance-live-bridge': {
        'task':     'apps.auto_attendance.tasks.run_live_bridge',
        'schedule': crontab(minute='*/5'),
    },
    # Smart Geo push backup for the face-verification reminder: a no-op until the push rule is on and Firebase is configured.
    'auto-attendance-push-reminders': {
        'task':     'apps.auto_attendance.tasks.send_push_reminders',
        'schedule': crontab(minute='*'),
    },
    # Smart Geo retention: erases old exact coordinates and old rejected-event records. A no-op until the retention rules are set.
    'auto-attendance-retention': {
        'task':     'apps.auto_attendance.tasks.purge_location_evidence',
        'schedule': crontab(hour=3, minute=15),
    },
    # Runs daily at 00:05 IST — sends birthday wishes (email + in-app
    # notifications) to employees. Offset 5 min past midnight rather than
    # exactly 00:00 so it doesn't collide with other midnight-triggered jobs.
    'send-birthday-wishes': {
        'task':     'apps.hrms.tasks.send_birthday_wishes',
        'schedule': crontab(hour=0, minute=5),
    },
    # Runs once a year on 1st Jan at 00:01 IST — resets leave balances for the new year
    # and applies carry-forward from the previous year.
    'reset-annual-leave-balances': {
        'task':     'apps.hrms.tasks.reset_annual_leave_balances',
        'schedule': crontab(hour=0, minute=1, day_of_month=1, month_of_year=1),
    },
    # Runs on the 1st of every month at 00:01 IST — tops up 1/12th of
    # annual_days for LeavePolicy rows with accrual_frequency='monthly'.
    # Additive to reset-annual-leave-balances above, not overlapping with it
    # (that task excludes monthly-frequency policies from its own credit).
    'accrue-monthly-leave-balances': {
        'task':     'apps.hrms.tasks.accrue_monthly_leave_balances',
        'schedule': crontab(hour=0, minute=1, day_of_month=1),
    },
    # Runs daily at 00:10 IST — deducts any carried-forward leave whose
    # carry_forward_expiry_date has passed and is still unused. Offset 10 min
    # past midnight so it runs after send-birthday-wishes (00:05) rather than
    # colliding with it.
    'expire-unused-carry-forward': {
        'task':     'apps.hrms.tasks.expire_unused_carry_forward',
        'schedule': crontab(hour=0, minute=10),
    },
    # Runs daily at 10:00 IST — nudges managers who haven't approved payroll
    # attendance within 24 hours of the cycle being created.
    'send-payroll-approval-reminders': {
        'task':     'apps.payroll.tasks.send_payroll_approval_reminders',
        'schedule': crontab(hour=10, minute=0),
    },
    # Runs daily at 00:15 IST — closes any 'active' review cycle whose
    # period_end has passed, so late submissions stop being accepted.
    # Offset 15 min past midnight, after expire-unused-carry-forward (00:10).
    'close-review-cycles': {
        'task':     'apps.performance.tasks.close_expired_review_cycles',
        'schedule': crontab(hour=0, minute=15),
    },
    # Phase 5B Task F.1 — runs daily at 00:20 IST (after close-review-cycles,
    # 00:15), applying any approved/scheduled EmploymentAction whose
    # effective_date has arrived. Idempotent — safe to re-run or run twice.
    'apply-scheduled-employment-actions': {
        'task':     'apps.accounts.tasks.apply_scheduled_employment_actions',
        'schedule': crontab(hour=0, minute=20),
    },
    # Every hour at :05 (first at 00:05 IST) — moves employees whose approved position change takes effect today. Hourly, so a
    # worker that was down at midnight, or a position that was still occupied, is caught up the same day. Safe to re-run.
    'apply-due-position-changes': {
        'task':     'apps.accounts.tasks_position_change.apply_due_position_changes',
        'schedule': crontab(minute=5),
    },
    # Every hour at :10 (first at 00:10 IST) — confirms employees whose scheduled confirmation date has come, and tries the
    # confirmation letters again that could not be e-mailed (up to five times). Safe to re-run: nobody is confirmed or mailed twice.
    'process-confirmations': {
        'task':     'apps.accounts.tasks_confirmation.process_confirmations',
        'schedule': crontab(minute=10),
    },
    # Runs daily at 06:00 IST — tells the employee, their manager and in-scope HR that a joining date has arrived. Only a
    # notification: the employee's Employment Stage is derived and does not depend on this running.
    'notify-joining-today': {
        'task':     'apps.accounts.tasks.notify_joining_today',
        'schedule': crontab(hour=6, minute=0),
    },
    # Every 5 minutes — recovery sweep for bulk-import activation emails: re-queues invitations whose worker died, whose retry is
    # due, or that were never queued because Redis was down. Safe to overlap: each invitation is claimed under a row lock.
    'requeue-stale-import-invites': {
        'task':     'apps.accounts.tasks.requeue_stale_import_invites',
        'schedule': 300.0,
    },
    # Every 2 minutes — recovery sweep for bulk-import JOBS: queues jobs nobody picked up (Redis was down) and jobs whose worker
    # died (their lease expired); the job then resumes at its database checkpoint. Safe to overlap.
    'requeue-stale-import-jobs': {
        'task':     'apps.accounts.tasks.requeue_stale_import_jobs',
        'schedule': 120.0,
    },
    # Daily at 03:30 IST — deletes finished import jobs and their row-level errors after the 30-day retention period.
    'purge-old-import-jobs': {
        'task':     'apps.accounts.tasks.purge_old_import_jobs',
        'schedule': crontab(hour=3, minute=30),
    },
    # Daily at 03:40 IST — deletes AI voice-assistant metrics rows (VoiceAssistantEvent) older than
    # VOICE_ASSISTANT_EVENT_RETENTION_DAYS (default 90), in batches. AuditLog rows are not touched.
    'purge-old-voice-assistant-events': {
        'task':     'apps.voice_commands.tasks.purge_old_voice_assistant_events',
        'schedule': crontab(hour=3, minute=40),
    },
}

# ─── DRF ─────────────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'apps.accounts.authentication.CookieJWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon':                 '300/hour',
        'user':                 '3000/hour',
        'login':                '200/hour',
        'forgot_password':      '30/hour',
        'reset_password':       '50/hour',
        'otp_verify':           '50/hour',
        'resend_invite':        '5/hour',
        # Paid voice paths (each call bills a provider), limited per signed-in user. Tunable per environment through
        # these env vars without a code change - see apps/voice_commands/throttles.py.
        'voice_speak':          env('VOICE_SPEAK_RATE', default='150/hour'),
        'voice_transcribe':     env('VOICE_TRANSCRIBE_RATE', default='60/hour'),
        'voice_llm':            env('VOICE_LLM_RATE', default='40/hour'),
        # Live speech sessions over WebSockets (Phase 2D) - one session = one utterance.
        'voice_stream':         env('VOICE_STREAM_RATE', default='120/hour'),
        # A polling internal system (e.g. Project Budget & Tracking)
        # reasonably needs more headroom than a human-facing anon action
        # like login/forgot-password, but still capped well under
        # anything resembling a scrape. Raised from 120/hour so a full
        # paginated sync plus individual employee lookups doesn't get
        # throttled mid-sync.
        'external_api':         '600/hour',
        'external_webhook':     '6000/hour',
    },
    'EXCEPTION_HANDLER': 'config.exceptions.custom_exception_handler',
}

# ─── JWT ─────────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

# ─── Email ───────────────────────────────────────────────────────────────────
EMAIL_BACKEND      = (
    'django.core.mail.backends.console.EmailBackend'
    if DEBUG
    else 'django.core.mail.backends.smtp.EmailBackend'
)
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL', default='Aira HRMS <noreply@hrms.com>')
# Seconds to wait on the mail server before giving up. Django's default is to wait forever, which can hang a worker.
EMAIL_TIMEOUT = env.int('EMAIL_TIMEOUT', default=20)
# Activation invitations of a bulk employee import (apps/accounts/services_employee_import_invites.py).
EMPLOYEE_IMPORT_INVITE_MAX_ATTEMPTS  = 4
EMPLOYEE_IMPORT_INVITE_STALE_SECONDS = 600       # a "processing" invitation older than this is treated as abandoned (worker died)
EMPLOYEE_IMPORT_INVITE_RATE_LIMIT    = '20/m'    # per worker; keep below the sending limit of the mail account

# ── Face ID upgrade switches (Dec 2026 plan, see TEAM_CONTEXT.md) ──────────────
# Every switch below is OFF by default (except FACE_COLLEAGUE_CHECK), so deploying the code changes nothing until an operator turns a stage on in .env.
# Identity rules that never move with these switches: the 0.60 limit and the 0.55-0.60 reject band (services_face_matching).
# A face within the limit is refused when it fits another employee's Face ID as well or better (services_face_colleagues).
# ON by default: it stops a colleague punching for someone. False is an emergency switch only.
FACE_COLLEAGUE_CHECK          = env.bool('FACE_COLLEAGUE_CHECK', default=True)
# Phase 1b - extra face references per person, learned only from very confident punches (services_face_templates).
FACE_AUTO_TEMPLATE_LEARNING   = env.bool('FACE_AUTO_TEMPLATE_LEARNING', default=False)   # store new references
FACE_MULTI_TEMPLATE_MATCHING  = env.bool('FACE_MULTI_TEMPLATE_MATCHING', default=False)  # match against them too
# Phase 2 - the server names the head-turn direction for each capture (services_face_challenge).
FACE_DIRECTED_TURN_CHALLENGE  = env.bool('FACE_DIRECTED_TURN_CHALLENGE', default=False)
# Phase 2 - passive photo/screen check score from the capture (services_face_signals). 0 = recorded only, never decides.
FACE_PASSIVE_LIVENESS_MIN_SCORE = env.float('FACE_PASSIVE_LIVENESS_MIN_SCORE', default=0.0)
# Phase 3 - second recognition model, run silently next to face-api.js (services_face_shadow).
FACE_SHADOW_MODEL_VERSION     = env('FACE_SHADOW_MODEL_VERSION', default='')    # '' = no shadow model accepted
FACE_SHADOW_PRIMARY           = env.bool('FACE_SHADOW_PRIMARY', default=False)    # new model decides once enrolled
FACE_SHADOW_MATCH_MAX_DISTANCE = env.float('FACE_SHADOW_MATCH_MAX_DISTANCE', default=0.0)  # 0 = never decides
# Strict mode: a punch must ALSO be within this distance of the new-model reference, whatever face-api.js says. 0 = off.
# 1.05 suits SFace. Keep FACE_SHADOW_PRIMARY off with it. An enrolled employee's punch without a new-model result is refused.
FACE_SHADOW_AGREE_DISTANCE    = env.float('FACE_SHADOW_AGREE_DISTANCE', default=0.0)
# Transition mode, only while mobile app versions that cannot send a new-model result are still in use: a punch without one is
# decided by face-api.js and the colleague check. A result that IS sent must still agree. face_shadow_status shows when to end it.
FACE_SHADOW_ALLOW_MISSING     = env.bool('FACE_SHADOW_ALLOW_MISSING', default=False)
# Reject band just under the new model's limit (same idea as face-api.js's 0.55-0.60 band), and how tightly a person's
# silent-enrolment samples must agree (unit-length descriptors: distances run 0-2). Set both from the calibration report.
FACE_SHADOW_REJECT_BAND       = env.float('FACE_SHADOW_REJECT_BAND', default=0.05)
FACE_SHADOW_ENROL_MAX_SPREAD  = env.float('FACE_SHADOW_ENROL_MAX_SPREAD', default=0.9)
# Phase 4 - minimum capture quality (0-1) for a new registration; 0 = record the score only.
FACE_REGISTRATION_MIN_QUALITY = env.float('FACE_REGISTRATION_MIN_QUALITY', default=0.0)
# Length of the main face descriptor (128 for face-api.js). 0 = any length is accepted; set it once every client is confirmed
# to send that size, and a wrong-sized descriptor is refused at registration and punch (services_face_descriptor).
FACE_EMBEDDING_DIMENSION = env.int('FACE_EMBEDDING_DIMENSION', default=0)
# Server-side face check from one small face picture per punch (TEAM_CONTEXT plan Phase 3, services_face_server_check).
#   off     - nothing happens (default);
#   record  - the picture is checked and the distances are written on the attempt row; never decides;
#   enforce - a punch whose picture is missing, unreadable or does not match is refused (fails closed).
# The picture is held only encrypted in the cache until the punch reads it, then checked in memory and discarded.
# Switched in the app (Settings -> Attendance Rules -> Face ID upgrades; services_face_switches.py), default off. This
# variable is the SERVER OVERRIDE: unset (default) = the in-app switch decides; any value wins (off = emergency off).
FACE_SERVER_CROP_CHECK = env('FACE_SERVER_CROP_CHECK', default='')
FACE_SERVER_MODEL_DIR = env('FACE_SERVER_MODEL_DIR', default=str(BASE_DIR / 'face_models'))  # manage.py face_server_models
# Enforce limits, set from the record-mode report (face_clockin_report "[Server face check]"): how far the picture's own
# descriptor may be from what the browser sent (tamper signal) and from the employee's references (the usual 0.60 limit).
FACE_SERVER_CROP_MAX_CLIENT_DISTANCE = env.float('FACE_SERVER_CROP_MAX_CLIENT_DISTANCE', default=0.45)
FACE_SERVER_CROP_MAX_REFERENCE_DISTANCE = env.float('FACE_SERVER_CROP_MAX_REFERENCE_DISTANCE', default=0.60)
# Bulk employee import as a background job (apps/accounts/services_employee_import_job.py).
EMPLOYEE_IMPORT_CHUNK_SIZE           = 2000      # rows handled per Celery task run before the next run is queued
EMPLOYEE_IMPORT_COMMIT_BATCH         = 25        # rows per database transaction (keeps locks short; a file this small is all-or-nothing)
EMPLOYEE_IMPORT_JOB_MAX_ROWS         = 5000      # the whole workbook is read into memory: raise only after a streaming reader exists
EMPLOYEE_IMPORT_JOB_LEASE_SECONDS    = 600       # a worker owns a job this long; if it dies the lease expires and the job resumes

OTP_EXPIRY_MINUTES = 10
# Asking for another code inside this window does not issue one (it would cancel the code still on its way to the person).
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_MINUTES = 30

CORS_ALLOWED_ORIGINS = env.list(
    'CORS_ALLOWED_ORIGINS',
    default=['http://localhost:3000'],
)
CORS_ALLOW_CREDENTIALS = True
CORS_PREFLIGHT_MAX_AGE = 86400

# Production origins (e.g. the deployed frontend/admin domain) must be supplied via env.
CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[])

# ─── CSRF: deliberate reliance on SameSite, not a token check ────────────────
# DRF's APIView.as_view() always disables Django's CsrfViewMiddleware for API
# views; DRF only re-enables a CSRF check itself when SessionAuthentication is
# the authenticating class (SessionAuthentication.enforce_csrf()). This app's
# DEFAULT_AUTHENTICATION_CLASSES is apps.accounts.authentication.CookieJWTAuthentication
# (see below), which reads the JWT straight from the httpOnly aira_access_token
# cookie — so that CSRF check path never runs, and no separate CSRF token is
# issued or verified anywhere in this stack.
#
# The only thing preventing a cross-site page from riding that cookie into a
# state-changing request is SameSite=Lax on aira_access_token/aira_refresh_token
# (set in accounts/views.py's LoginView/TokenRefreshAPIView) — every modern
# browser withholds a Lax cookie from cross-site POST/PUT/PATCH/DELETE and from
# any cross-site fetch/XHR regardless of method, which covers this API (JSON,
# no state-changing GETs). This is an accepted, explicit design choice, not an
# oversight — revisit with a real double-submit CSRF token if a client that
# doesn't honor SameSite ever needs to be supported.

if DEBUG:
    # Dev-only: allow any localhost port (Flutter web) and any 192.168.x.x port
    # (local network devices). Not active in production — CORS_ALLOWED_ORIGINS only.
    CORS_ALLOWED_ORIGIN_REGEXES = [
        r'^http://localhost(:\d+)?$',
        r'^http://192\.168\.\d+\.\d+(:\d+)?$',
    ]
    # Allow Django admin CSRF from localhost (any port) in development.
    CSRF_TRUSTED_ORIGINS += [
        'http://localhost:8000',
        'http://localhost:8001',
        'http://localhost:8008',
        'http://127.0.0.1:8000',
        'http://127.0.0.1:8001',
        'http://127.0.0.1:8008',
    ]

# ─── Upload limits ────────────────────────────────────────────────────────────
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024   # 5 MB JSON body
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB files

# ─── Security (production only) ───────────────────────────────────────────────
if not DEBUG:
    # Daphne is always reached over plain HTTP internally (Nginx terminates
    # TLS and forwards to 127.0.0.1) - without this, Django has no way to
    # know the original request was HTTPS, so SECURE_SSL_REDIRECT below
    # would redirect every request to HTTPS and then see the redirected
    # request as insecure too, looping forever. Nginx sets X-Forwarded-Proto
    # on every proxied request (both the direct /admin/, /ws/ paths and the
    # Next.js server's own internal /api/* rewrite, which forwards the
    # headers of the original request it received) - trust it.
    SECURE_PROXY_SSL_HEADER         = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT             = True
    SECURE_HSTS_SECONDS             = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS  = True
    SECURE_HSTS_PRELOAD             = True
    SESSION_COOKIE_SECURE           = True
    CSRF_COOKIE_SECURE              = True
    SECURE_BROWSER_XSS_FILTER       = True
    SECURE_CONTENT_TYPE_NOSNIFF     = True
    X_FRAME_OPTIONS                 = 'DENY'

# ─── Logging ─────────────────────────────────────────────────────────────────
LOGS_DIR = BASE_DIR / 'logs'
LOGS_DIR.mkdir(exist_ok=True)

# `manage.py test` runs exercise real code paths (handle_transcript,
# sarvam_client, audit._record, ...) that log exactly like production
# traffic, and until now those entries landed in the SAME files real dev/
# production usage does — indistinguishable from genuine events without
# reading each test's mocks. Confirmed directly: every "Sarvam STT
# succeeded" line in logs/voice_commands.log, across every date, turned out
# on inspection to be test_sarvam_client.py's mocked fixture, not a real
# transcription — this made that file useless as a real-data source for
# calibrating anything (see voice_review_report's own docstring on why real
# data matters here). Test runs get their own subdirectory instead — same
# handlers/rotation/formatting, just never the same files.
RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == 'test'
# Hold switch for the activation emails of a bulk employee import. OFF unless explicitly turned on with the environment variable
# EMPLOYEE_IMPORT_INVITES_ENABLED=true: while it is off nothing is queued, claimed, tokenised or emailed by the web server, a Celery
# worker, the Beat sweep or the resend command, and every pending invitation stays exactly as it is. The test runner turns it on
# (every test mocks the mail function) so the pipeline can be exercised; tests of the hold itself switch it off again.
EMPLOYEE_IMPORT_INVITES_ENABLED = True if RUNNING_TESTS else env.bool('EMPLOYEE_IMPORT_INVITES_ENABLED', default=False)
# Switch for payslip emails (each employee's payslip PDF emailed on dispatch, and the Payslips step's "Resend emails"). OFF unless
# explicitly turned on with PAYSLIP_EMAIL_ENABLED=true: a TEMPORARY business decision, payslips are not emailed for now. While it is
# off, dispatch still publishes the payslips in the portal, sends the in-app notice and opens the employee query window, but no
# payslip email is sent, queued or replayed (Email Logs), and each payslip records that its email was skipped. Turning it back on
# never sends those skipped emails. Every other email (OTP, onboarding, password reset, payslip queries...) is unaffected. The test
# runner turns it on (every test mocks the mail function); the tests of the switch itself turn it off.
PAYSLIP_EMAIL_ENABLED = True if RUNNING_TESTS else env.bool('PAYSLIP_EMAIL_ENABLED', default=False)
# The test runner never talks to ImageKit: CI only has placeholder keys, so every real upload came back 403 and each test that stores a
# file failed or answered 500. core.storage keeps uploaded files in memory instead (see _OfflineImageKit). Never on outside tests.
IMAGEKIT_OFFLINE = RUNNING_TESTS
_LOG_DIR = (LOGS_DIR / 'test') if RUNNING_TESTS else LOGS_DIR
_LOG_DIR.mkdir(exist_ok=True)

# Windows cannot rename a log file that another process has open (runserver's
# watcher and server processes both load this config), so rotation failed
# with PermissionError [WinError 32]. See core/logging_handlers.py. Linux
# (production) keeps the standard handler.
_ROTATING_FILE_HANDLER = (
    'core.logging_handlers.WindowsSafeRotatingFileHandler'
    if sys.platform == 'win32'
    else 'logging.handlers.RotatingFileHandler'
)

# Sign-in and error logs are security logs: CERT-In's 2022 directions require keeping them for 180 days. Several processes
# (gunicorn workers, Celery) write the same files, so the app must not rotate them itself (each process would rename the file
# under the others and lose lines). On the server they are written with WatchedFileHandler, which reopens the file after an
# outside rotation, and the system's logrotate rotates them daily keeping 180 days: deploy/logrotate-aira.conf, installed by
# deploy/deploy.sh. Copy them off the server as well (backup or log shipping), so a compromised server cannot erase its own trail.
def _security_log_handler(level: str, filename: str) -> dict:
    handler = {'level': level, 'filename': _LOG_DIR / filename, 'formatter': 'verbose', 'encoding': 'utf-8'}
    if sys.platform == 'win32':   # local Windows development only: see _ROTATING_FILE_HANDLER above
        return {**handler, 'class': _ROTATING_FILE_HANDLER, 'maxBytes': 5 * 1024 * 1024, 'backupCount': 5}
    return {**handler, 'class': 'logging.handlers.WatchedFileHandler'}


LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '[{asctime}] {levelname} {name} — {message}',
            'style': '{',
        },
    },
    'handlers': {
        'auth_file': _security_log_handler('INFO', 'auth.log'),
        'error_file': _security_log_handler('WARNING', 'errors.log'),
        'voice_commands_file': {
            'level': 'INFO',
            'class': _ROTATING_FILE_HANDLER,
            'filename': _LOG_DIR / 'voice_commands.log',
            'maxBytes': 5 * 1024 * 1024,  # 5 MB per file
            'backupCount': 5,
            'formatter': 'verbose',
            'encoding': 'utf-8',
        },
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'loggers': {
        # Keyed 'apps.accounts' (not a bare 'accounts' string) — every module
        # in this app logs via logging.getLogger(__name__), which resolves to
        # 'apps.accounts.<module>' (e.g. 'apps.accounts.views'). A bare
        # 'accounts' key doesn't match that hierarchy (see the
        # 'apps.voice_commands' entry below for the same reasoning) and
        # silently catches nothing — every INFO-level login/logout/OTP event
        # fell through to the root logger's WARNING threshold and vanished.
        'apps.accounts': {
            'handlers': ['auth_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        'django': {
            'handlers': ['error_file', 'console'],
            'level': 'WARNING',
            'propagate': False,
        },
        # `manage.py runserver` (daphne) prints one line per request ("HTTP GET /api/... 200") through this logger at INFO. With no
        # handler for it those lines were dropped, so only 4xx/5xx replies ever appeared in the terminal.
        'daphne.management.commands.runserver': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        # Keyed 'apps.voice_commands' (not a bare 'voice_commands' string) —
        # every module in this app logs via logging.getLogger(__name__), which
        # resolves to 'apps.voice_commands.<module>' (e.g.
        # 'apps.voice_commands.conversation'). Python's logging hierarchy walks
        # up dotted parents, so a logger registered here as 'apps.voice_commands'
        # catches every submodule's calls via propagation. A bare 'voice_commands'
        # key (mirroring the 'accounts' entry above literally) would NOT match
        # that hierarchy and would silently catch nothing.
        'apps.voice_commands': {
            'handlers': ['voice_commands_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
    'root': {
        'handlers': ['error_file', 'console'],
        'level': 'WARNING',
    },
}
 
