"""Saved views of the Employee Directory: each person's own named columns, filters and sort."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django.db import transaction

from apps.accounts.models import EmployeeDirectoryView, User
from apps.accounts.services_directory import parse_columns, parse_toolbar
from apps.accounts.services_directory_base import DirectoryField
from apps.accounts.services_directory_filters import DirectoryQueryError, parse_filters, parse_sort

MAX_VIEWS = 30
MAX_NAME = 60


def clean_config(raw: Any, fields: Mapping[str, DirectoryField]) -> dict:
    """The setup to store, refused if any part of it is not something this person may use. A search is not part of a view."""
    if not isinstance(raw, dict):
        raise DirectoryQueryError('The view is not valid.')
    toolbar = parse_toolbar(raw.get('toolbar'))
    toolbar.pop('search', None)
    sort = parse_sort(raw.get('sort'), fields)
    parse_filters(raw.get('filters'), fields)
    return {
        'columns': [item.key for item in parse_columns(raw.get('columns'), fields)],
        'filters': [{'field': entry['field'], 'op': entry['op'], 'value': entry.get('value')} for entry in raw.get('filters') or []],
        'sort': {'field': sort.field.key, 'direction': 'desc' if sort.is_descending else 'asc'} if sort else None,
        'toolbar': toolbar,
    }


def _still_usable(parse, value: Any, fields: Mapping[str, DirectoryField]) -> bool:
    try:
        parse(value, fields)
    except DirectoryQueryError:
        return False
    return True


def view_payload(view: EmployeeDirectoryView, fields: Mapping[str, DirectoryField]) -> dict:
    """The view as its owner may use it today. Parts that need a permission they no longer hold (or a field that no longer
    exists) are left out, and `has_removed_parts` says so, because a list with a filter missing shows more people."""
    stored = view.config
    columns = [key for key in stored.get('columns', []) if key in fields]
    filters = [entry for entry in stored.get('filters', []) if _still_usable(parse_filters, [entry], fields)]
    sort = stored.get('sort') if _still_usable(parse_sort, stored.get('sort'), fields) else None
    return {
        'id': str(view.pk), 'name': view.name, 'is_default': view.is_default,
        'config': {'columns': columns, 'filters': filters, 'sort': sort, 'toolbar': stored.get('toolbar', {})},
        'has_removed_parts': (len(columns), len(filters), sort) != (len(stored.get('columns', [])), len(stored.get('filters', [])), stored.get('sort')),
    }


def _clean_name(user: User, raw: Any, view: EmployeeDirectoryView | None = None) -> str:
    name = ' '.join(raw.split()) if isinstance(raw, str) else ''
    if not name or len(name) > MAX_NAME or '\x00' in name:
        raise DirectoryQueryError(f'Give the view a name of up to {MAX_NAME} characters.')
    others = EmployeeDirectoryView.objects.filter(user=user, name__iexact=name)
    if (others.exclude(pk=view.pk) if view else others).exists():
        raise DirectoryQueryError('You already have a view with this name.')
    return name


@transaction.atomic
def save_view(user: User, data: Mapping[str, Any], fields: Mapping[str, DirectoryField], view: EmployeeDirectoryView | None = None) -> EmployeeDirectoryView:
    """Creates a view, or changes the given parts (name, config, is_default) of an existing one."""
    User.objects.select_for_update().get(pk=user.pk)      # one change at a time per person: the limit, the name and the default
    if view is None:
        if EmployeeDirectoryView.objects.filter(user=user).count() >= MAX_VIEWS:
            raise DirectoryQueryError(f'You can keep up to {MAX_VIEWS} views. Delete one first.')
        view = EmployeeDirectoryView(user=user, name=_clean_name(user, data.get('name')), config=clean_config(data.get('config'), fields))
    else:
        if 'name' in data:
            view.name = _clean_name(user, data['name'], view)
        if 'config' in data:
            view.config = clean_config(data['config'], fields)
    if 'is_default' in data:
        if not isinstance(data['is_default'], bool):
            raise DirectoryQueryError('The view is not valid.')
        view.is_default = data['is_default']
        if view.is_default:
            EmployeeDirectoryView.objects.filter(user=user, is_default=True).exclude(pk=view.pk).update(is_default=False)
    view.save()
    return view
