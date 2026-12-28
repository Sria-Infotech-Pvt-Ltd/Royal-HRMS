"""Smart Geo's contribution to Settings > Notifications: the face-check push reminder switch and its timing options.

It reads and writes the existing Smart Geo rules through services/rules.py (same validation and audit as the rules screen).
Seeing it needs Smart Geo manage or settings.edit; changing it needs the same ALL-BRANCHES manager the rules API requires.
"""
from apps.auto_attendance.services import push_sender, rules
from apps.auto_attendance.services.scope import can_manage, scope_branch_id
from apps.notifications.notification_switches import Option, Switch, SwitchError

GROUP = 'Smart Geo attendance'
SWITCH_KEY = 'smart_geo_push_reminders'
NOTICES_KEY = 'smart_geo_attendance_notices'
CONFIRM_ON = 'This sends a push to every employee enabled for Smart Geo who arrived and has not done the face check'
NOT_CONFIGURED = 'Server push needs Firebase set up on the server'
CONFIRM_NOTICES = 'This tells every employee enabled for Smart Geo, on their phone, when their office arrival or departure is recorded and, in live mode, when an automatic check-in or check-out is written'


def _can_edit(user) -> bool:
    """Same rule as RulesView.put: Smart Geo manage AND not limited to one branch."""
    return can_manage(user) and scope_branch_id(user) is None


def _can_see(user) -> bool:
    """Smart Geo managers, and Settings editors (who see it locked, with the reason)."""
    from core.permissions import has_perm
    return can_manage(user) or has_perm(user, 'settings.edit')


def _save(user, changes: dict, ip_address) -> None:
    if not _can_edit(user):  # the service itself checks nothing, so the check lives here too
        raise SwitchError('Only an all-branches Smart Geo manager can change this.', 403, SWITCH_KEY)
    try:
        rules.update_rules(user, changes, ip_address)
    except Exception as exc:
        message = getattr(exc, 'message', None) or str(exc)
        raise SwitchError(message, getattr(exc, 'http_status', 400), SWITCH_KEY) from exc


def _option(rule_name: str, unit: str) -> Option:
    rule = rules.CATALOGUE[rule_name]
    return Option(key=rule_name, label=rule.label, kind='int', default=rule.default, min=rule.low, max=rule.high, unit=unit,
                  get=lambda user, name=rule_name: rules.get(name),
                  set=lambda user, value, ip, name=rule_name: _save(user, {name: value}, ip))


def _status(user) -> dict:
    configured = push_sender.get_sender() is not None
    return {'kind': 'firebase', 'configured': configured, 'message': None if configured else NOT_CONFIGURED}


def _notices_switch() -> Switch:
    return Switch(
        key=NOTICES_KEY, group=GROUP, label='Arrival, departure and automatic check-in notices', icon='ti-map-pin',
        description=rules.CATALOGUE['attendance_notifications_enabled'].label,
        get=lambda user: bool(rules.get('attendance_notifications_enabled')),
        set=lambda user, value, ip: _save(user, {'attendance_notifications_enabled': value}, ip),
        can_edit=_can_edit, can_see=_can_see, status=_status, self_audited=True, confirm_on=CONFIRM_NOTICES,
        options=(_option('attendance_notice_max_delay_minutes', 'min'),),
    )


def smart_geo_switches() -> list[Switch]:
    return [_notices_switch(), Switch(
        key=SWITCH_KEY, group=GROUP, label='Face-check push reminders', icon='ti-bell-ringing',
        description=rules.CATALOGUE['push_reminders_enabled'].label,
        get=lambda user: bool(rules.get('push_reminders_enabled')),
        set=lambda user, value, ip: _save(user, {'push_reminders_enabled': value}, ip),
        can_edit=_can_edit, can_see=_can_see, status=_status, self_audited=True, confirm_on=CONFIRM_ON,
        options=tuple(_option(name, unit) for name, unit in (('push_first_delay_minutes', 'min'), ('push_repeat_minutes', 'min'), ('push_max_per_day', 'per day'))),
    )]
