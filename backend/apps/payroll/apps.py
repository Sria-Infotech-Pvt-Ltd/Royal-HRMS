from django.apps import AppConfig


class PayrollConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.payroll'

    def ready(self):
        from apps.payroll import signals_outdated  # noqa: F401  (registers the receivers)
