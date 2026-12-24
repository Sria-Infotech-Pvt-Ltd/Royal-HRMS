from django.apps import AppConfig


class AutoAttendanceConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.auto_attendance'
    label = 'auto_attendance'
    verbose_name = 'Smart Geo Attendance'

    def ready(self):
        from apps.auto_attendance import signals  # noqa: F401 - connects the geofence sync receivers
        from apps.auto_attendance import notification_switches
        from apps.auto_attendance.services import rules
        from apps.notifications import notification_switches as registry
        registry.register(notification_switches.smart_geo_switches, reset_cache=rules.clear_cache)
