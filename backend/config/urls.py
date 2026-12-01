from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('apps.accounts.urls')),
    path('api/branch/', include('apps.branch.urls')),
    path('api/announcements/', include('apps.announcements.urls')),
    path('api/recruitment/',   include('apps.recruitment.urls')),
    path('api/',               include('apps.hrms.urls')),
    path('api/attendance/',    include('apps.attendance.urls')),
    path('api/assessments/',   include('apps.assessments.urls')),
    path('api/notifications/', include('apps.notifications.urls')),
    path('api/approvals/',     include('apps.approvals.urls')),
    path('api/training/',      include('apps.training.urls')),
    path('api/',               include('apps.performance.urls')),   # performance/ and appraisals/
    path('api/dashboard/',     include('apps.dashboard.urls')),
    path('api/payroll/',       include('apps.payroll.urls')),
    path('api/voice/',         include('apps.voice_commands.urls')),
    path('api/assets/',        include('apps.assets.urls')),
    path('api/platform-admin/', include('apps.tenants.urls')),
    path('api/public/',        include('apps.tenants.urls_public')),
]
 
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

 