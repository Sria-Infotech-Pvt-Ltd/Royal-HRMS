"""Runtime configuration gate for Smart Geo Attendance. Everything here fails closed."""
from dataclasses import dataclass

from django.conf import settings

from apps.auto_attendance.models import AutoAttendanceSettings

ALLOWED_ENVIRONMENTS = ('production', 'emulator')


class FeatureUnavailable(Exception):
    """The feature cannot be used right now; `code` is a stable machine-readable reason."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class RuntimeIdentity:
    """Trusted identifiers bound into every signed challenge and event. Never taken from the client."""

    project_id: str
    environment: str
    app_id: str


def runtime_identity() -> RuntimeIdentity:
    """The configured identifiers; raises FeatureUnavailable('NOT_CONFIGURED') until all three are valid."""
    project_id = (settings.AUTO_ATTENDANCE_PROJECT_ID or '').strip()
    environment = (settings.AUTO_ATTENDANCE_ENVIRONMENT or '').strip()
    app_id = (settings.AUTO_ATTENDANCE_APP_ID or '').strip()
    if not project_id or not app_id or environment not in ALLOWED_ENVIRONMENTS:
        raise FeatureUnavailable('NOT_CONFIGURED', 'Smart Geo Attendance is not configured on this server.')
    return RuntimeIdentity(project_id, environment, app_id)


def require_feature_enabled() -> AutoAttendanceSettings:
    """The settings row when the global switch is on and the runtime identity is configured."""
    config = AutoAttendanceSettings.load()
    if not config.is_enabled:
        raise FeatureUnavailable('FEATURE_DISABLED', 'Smart Geo Attendance is not enabled.')
    runtime_identity()
    return config
