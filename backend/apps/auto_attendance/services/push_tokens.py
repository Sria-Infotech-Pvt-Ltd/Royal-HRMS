"""Register, replace and forget the phone's push address. Needs the same standing as uploading: an active device, an eligible employee, consent."""
from apps.auto_attendance.models import AutoPushToken
from apps.auto_attendance.services.device_gate import assert_registry_authorizes
from apps.auto_attendance.services.device_lifecycle import get_registry


def register(employee, token: str) -> None:
    assert_registry_authorizes(get_registry(employee), employee)   # raises the same refusals as an upload would
    AutoPushToken.objects.update_or_create(employee=employee, defaults={'token': token})


def forget(user_ids) -> int:
    """Delete the push address of these employees (logout, device revoked, consent withdrawn). Never raises for a missing row."""
    ids = list(user_ids)
    return AutoPushToken.objects.filter(employee_id__in=ids).delete()[0] if ids else 0
