"""
One readable sentence per audit event, shared by the employee drawer's Audit Trail card and Settings > Audit Log.

Only field NAMES are described, never the old/new values: those stay in AuditLog.changes for the record, and a screen that
lists who did what should not also print a mobile number or a login email.
"""
from __future__ import annotations

REVEALED_FIELD_LABELS = {
    'pan_number': 'PAN',
    'aadhaar_number': 'Aadhaar',
    'name_as_per_aadhar': 'name as per Aadhaar',
    'account_number': 'bank account',
    'ifsc_code': 'IFSC code',
    'uan_number': 'UAN',
    'esi_number': 'ESI number',
    'pf_number': 'PF number',
    'passport_number': 'passport number',
}

UPDATED_FIELD_LABELS = {
    'phone': 'mobile number',
    'email': 'login email',
    'full_name': 'name',
    'date_of_joining': 'date of joining',
    'date_of_birth': 'date of birth',
    'employee_type': 'employment type',
    'work_location': 'work location',
    'work_mode': 'work mode',
}

POSITION_CHANGE_EVENTS = {
    'position_change_submitted': 'requested a position change',
    'position_change_approved': 'approved a position change',
    'position_change_rejected': 'rejected a position change',
    'position_change_cancelled': 'cancelled a position change',
    'position_change_applied': 'put a position change into effect',
    'position_change_not_applied': 'could not put a position change into effect',
    'position_change_admin_override': 'raised a position change as an administrator',
    'position_change_settings_updated': 'updated the position change settings',
    'position_change_approver_added': 'named a position change approver',
    'position_change_approver_removed': 'removed a position change approver',
}

# Keys of AuditLog.changes for employee_updated that describe the employee or the edit, not a changed field.
_CONTEXT_KEYS = {'employee_id', 'reason'}


def _humanise(key: str) -> str:
    return key.replace('_', ' ')


def person_change(before, after) -> dict:
    """{'from', 'to'} of a field that names a person (reporting manager, approver), by employee ID; blank for nobody."""
    return {'from': (before.employee_id or '') if before else '', 'to': (after.employee_id or '') if after else ''}


def describe_audit_event(actor_name: str, action: str, changes: dict | None) -> str:
    """'Admin revealed PAN, bank account' / 'Admin updated mobile number, login email' / the plain action otherwise."""
    changes = changes or {}
    if action == 'sensitive_reveal':
        labels = [REVEALED_FIELD_LABELS.get(key, _humanise(key)) for key in changes.get('fields', [])]
        return f'{actor_name} revealed {", ".join(labels)}' if labels else f'{actor_name} revealed sensitive fields'
    if action == 'employee_updated':
        # `full_name` is also stored as the employee's display name; it only counts as an edit when it is a from/to pair.
        keys = [key for key, value in changes.items() if key not in _CONTEXT_KEYS and isinstance(value, dict)]
        labels = [UPDATED_FIELD_LABELS.get(key, _humanise(key)) for key in keys]
        return f'{actor_name} updated {", ".join(labels)}' if labels else f'{actor_name} updated the record'
    if action in ('document_uploaded', 'document_replaced'):
        verb = 'replaced' if action == 'document_replaced' else 'uploaded'
        return f'{actor_name} {verb} {_humanise(changes.get("document_type", "a document"))}'
    if action in POSITION_CHANGE_EVENTS:
        number = changes.get('request_number')
        return f'{actor_name} {POSITION_CHANGE_EVENTS[action]}' + (f' ({number})' if number else '')
    if action == 'profile_viewed_self':
        return f'{actor_name} viewed their own record'
    return ''
