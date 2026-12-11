"""Audit trail through the existing AuditLog. Never receives tokens, keys, signatures, codes or face data."""
from apps.accounts.models import AuditLog

MODULE = 'auto_attendance'


def record(actor, action: str, *, object_id='', changes: dict | None = None, ip_address: str | None = None) -> None:
    AuditLog.objects.create(
        user=actor, action=action, module=MODULE, object_id=str(object_id), changes=changes or {}, ip_address=ip_address,
    )
