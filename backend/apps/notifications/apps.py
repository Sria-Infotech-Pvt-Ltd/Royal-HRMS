from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name  = 'apps.notifications'
    label = 'notifications'

    def ready(self):
        import apps.notifications.signals  # noqa: F401
        import apps.notifications.signals_work_from_home  # noqa: F401
        from apps.notifications import default_switches, notification_switches
        notification_switches.register(default_switches.core_switches, first=True)
