from django.apps import AppConfig


class AutoAttendanceConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.auto_attendance'
    label = 'auto_attendance'
    verbose_name = 'Smart Geo Attendance'

    def ready(self):
        from apps.auto_attendance import signals  # noqa: F401 - connects the geofence sync receivers
