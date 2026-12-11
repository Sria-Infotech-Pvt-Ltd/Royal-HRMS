from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from apps.platform_core.views_health import HealthCheckView

# A malformed id or token under /api/ gets a JSON "not found" message instead of an HTML page (see config/exceptions.py).
handler404 = 'config.exceptions.json_page_not_found'

urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', HealthCheckView.as_view(), name='health-check'),
    path('api/', include('apps.accounts.urls')),
    path('api/branch/', include('apps.branch.urls')),
    path('api/announcements/', include('apps.announcements.urls')),
    path('api/recruitment/',   include('apps.recruitment.urls')),
    path('api/',               include('apps.hrms.urls')),
    # Must come before api/attendance/ so the more specific prefix is matched first.
    path('api/attendance/auto/', include('apps.auto_attendance.urls')),
    path('api/attendance/',    include('apps.attendance.urls')),
    path('api/assessments/',   include('apps.assessments.urls')),
    path('api/notifications/', include('apps.notifications.urls')),
    path('api/dashboard/',     include('apps.dashboard.urls')),
    path('api/payroll/',       include('apps.payroll.urls')),
    path('api/voice/',         include('apps.voice_commands.urls')),
    path('api/performance/',   include('apps.performance.urls')),
    path('api/search/',        include('apps.global_search.urls')),
    path('api/v1/platform/', include('apps.platform_core.urls')),
]
 
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

 