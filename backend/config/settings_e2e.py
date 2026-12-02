"""Settings for the browser (end-to-end) test server: the normal settings with Redis switched off (in-process cache, channel layer and background
jobs), so the test run never waits on, or depends on, a Redis server. Use only with the throwaway e2e database. See docs/payroll/E2E_README.md."""
from config.settings import *  # noqa: F401,F403

CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}
CELERY_BROKER_URL = 'memory://'
CELERY_RESULT_BACKEND = 'cache+memory://'
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
