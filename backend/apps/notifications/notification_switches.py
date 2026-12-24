"""Registry of switches shown on Settings > Notifications. Any app contributes its own; nothing is listed centrally.

A provider is a function returning a list of `Switch` objects. Apps register theirs from `AppConfig.ready()`:

    from apps.notifications import notification_switches as registry
    registry.register(my_switches)          # def my_switches() -> list[registry.Switch]

The catalog view only asks each switch to read, check permission, validate and save; it knows no category by name.
"""
import logging
from dataclasses import dataclass, field
from typing import Callable

from django.db import transaction

from apps.accounts.models import AuditLog

logger = logging.getLogger(__name__)

MODULE = 'notifications'


class SwitchError(Exception):
    def __init__(self, message: str, http_status: int = 400, key: str = ''):
        super().__init__(message)
        self.message, self.http_status, self.key = message, http_status, key


@dataclass(frozen=True)
class Option:
    """A numeric or text sub-setting under a switch (kind 'int' or 'text')."""
    key: str
    label: str
    kind: str
    get: Callable[[object], object]
    set: Callable[[object, object, str | None], None]
    default: object = None
    min: int | None = None
    max: int | None = None
    unit: str = ''  # short suffix shown after the input, e.g. 'min'


@dataclass(frozen=True)
class Switch:
    key: str
    group: str
    label: str
    description: str
    icon: str
    get: Callable[[object], bool]
    set: Callable[[object, bool, str | None], None]
    can_edit: Callable[[object], bool] = lambda user: True
    can_see: Callable[[object], bool] = lambda user: True
    status: Callable[[object], dict | None] | None = None
    options: tuple = ()
    self_audited: bool = False  # the setter already writes its own audit entry
    confirm_on: str = ''        # when set, the screen asks for confirmation with this text before turning the switch ON


_providers: list[Callable[[], list[Switch]]] = []
_cache_resets: list[Callable[[], None]] = []


def register(provider: Callable[[], list[Switch]], reset_cache: Callable[[], None] | None = None, first: bool = False) -> None:
    """`first=True` lists this provider's switches before the others (the general categories use it)."""
    if provider not in _providers:
        _providers.insert(0, provider) if first else _providers.append(provider)
    if reset_cache and reset_cache not in _cache_resets:
        _cache_resets.append(reset_cache)


def all_switches() -> list[Switch]:
    found: dict[str, Switch] = {}
    for provider in _providers:
        for switch in provider():
            found[switch.key] = switch
    return list(found.values())


def _option_view(switch: Switch, option: Option, user, editable: bool) -> dict:
    return {'key': option.key, 'label': option.label, 'kind': option.kind, 'value': option.get(user), 'default': option.default,
            'min': option.min, 'max': option.max, 'unit': option.unit, 'canEdit': editable}


def _switch_view(switch: Switch, user) -> dict:
    editable = bool(switch.can_edit(user))
    view = {'key': switch.key, 'label': switch.label, 'description': switch.description, 'icon': switch.icon,
            'value': bool(switch.get(user)), 'canEdit': editable}
    if switch.confirm_on:
        view['confirmOn'] = switch.confirm_on
    status = switch.status(user) if switch.status else None
    if status:
        view['status'] = status
    if switch.options:
        view['options'] = [_option_view(switch, option, user, editable) for option in switch.options]
    return view


def catalog_for(user) -> dict:
    groups: dict[str, list[dict]] = {}
    for switch in all_switches():
        if switch.can_see(user):
            groups.setdefault(switch.group, []).append(_switch_view(switch, user))
    return {'groups': [{'name': name, 'switches': items} for name, items in groups.items()]}


def _check_option_value(switch: Switch, option: Option, value):
    if option.kind == 'int':
        if isinstance(value, bool) or not isinstance(value, int):
            raise SwitchError(f'{option.label} must be a whole number.', 400, switch.key)
        if (option.min is not None and value < option.min) or (option.max is not None and value > option.max):
            raise SwitchError(f'{option.label} must be from {option.min} to {option.max}.', 400, switch.key)
        return value
    text = value.strip() if isinstance(value, str) else None
    if text is None:
        raise SwitchError(f'{option.label} must be text.', 400, switch.key)
    return text


def _plan(user, changes, options) -> tuple[list, list]:
    by_key = {switch.key: switch for switch in all_switches() if switch.can_see(user)}
    plan: list = []
    for item in changes:
        switch = by_key.get(item.get('key'))
        if switch is None:
            raise SwitchError(f'Unknown notification switch: {item.get("key")}', 400, str(item.get('key')))
        if not isinstance(item.get('value'), bool):
            raise SwitchError(f'{switch.label} must be on or off.', 400, switch.key)
        if not switch.can_edit(user):
            raise SwitchError('You do not have permission to change this setting.', 403, switch.key)
        plan.append((switch, item['value']))
    option_plan = []
    for item in options:
        switch = by_key.get(item.get('switch'))
        option = next((o for o in (switch.options if switch else ()) if o.key == item.get('key')), None)
        if switch is None or option is None:
            raise SwitchError(f'Unknown notification option: {item.get("switch")}.{item.get("key")}', 400, str(item.get('switch')))
        if not switch.can_edit(user):
            raise SwitchError('You do not have permission to change this setting.', 403, switch.key)
        option_plan.append((switch, option, _check_option_value(switch, option, item.get('value'))))
    return plan, option_plan


def apply_changes(user, changes: list, options: list, ip_address: str | None = None) -> None:
    """All-or-nothing: every item is checked first, then everything is saved in one transaction."""
    switch_plan, option_plan = _plan(user, changes, options)
    try:
        with transaction.atomic():
            for switch, value in switch_plan:
                before = bool(switch.get(user))
                switch.set(user, value, ip_address)
                if not switch.self_audited and before != value:
                    _audit(user, switch.key, before, value, ip_address)
            for switch, option, value in option_plan:
                before = option.get(user)
                option.set(user, value, ip_address)
                if not switch.self_audited and before != value:
                    _audit(user, f'{switch.key}.{option.key}', before, value, ip_address)
    except Exception:
        for reset in _cache_resets:
            reset()
        raise


def _audit(user, key: str, before, after, ip_address) -> None:
    AuditLog.objects.create(user=user, action='notification_setting_changed', module=MODULE, object_id=key,
                            changes={key: [before, after]}, ip_address=ip_address)
