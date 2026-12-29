"""Filters and sorting of the Employee Directory by any permitted field.

Everything a client sends is checked against the field list and the operators of that field's type before a query is built, and
values only ever reach the database as ORM parameters. A field the viewer may not see is refused with the same words as one
that does not exist, for filtering and sorting too: otherwise "PAN contains X" would reveal what the column hides.
"""
from __future__ import annotations

import datetime
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import F, IntegerField, Q, QuerySet, Value
from django.db.models.functions import Lower, NullIf

from apps.accounts.models import User
from apps.accounts.services_directory_base import DirectoryField
from apps.accounts.services_directory_sources import CHOICE, DATE, NUMBER, PRESENCE, TEXT, YES, Source, model_field
from core.employee_order import employee_id_order

IS_EMPTY, IS_NOT_EMPTY = 'is_empty', 'is_not_empty'
OPERATORS = {
    TEXT: ('contains', 'not_contains', 'equals', IS_EMPTY, IS_NOT_EMPTY),
    CHOICE: ('is', 'is_not'),
    DATE: ('on', 'before', 'after', 'between'),
    NUMBER: ('equals', 'greater_than', 'less_than', 'between'),
    PRESENCE: (IS_EMPTY, IS_NOT_EMPTY),
}
_LOOKUPS = {'on': 'exact', 'before': 'lt', 'after': 'gt', 'equals': 'exact', 'greater_than': 'gt', 'less_than': 'lt'}

MAX_FILTERS = 20
MAX_TEXT = 200
MAX_CHOICES = 100
NOT_SET = ''        # the dropdown value for "nothing recorded"
_NUMBER_LIMIT = Decimal(10) ** 12


class DirectoryQueryError(ValueError):
    """What is wrong with the request, in words safe to show."""


@dataclass(frozen=True)
class DirectoryFilter:
    field: DirectoryField
    op: str
    value: Any = None       # str, [str, ...], date, Decimal or a (from, to) pair, by field type and operator


@dataclass(frozen=True)
class DirectorySort:
    field: DirectoryField
    is_descending: bool = False


# ── Reading the request ────────────────────────────────────────────────────────

def known_field(fields: Mapping[str, DirectoryField], key: Any) -> DirectoryField:
    found = fields.get(key) if isinstance(key, str) else None
    if found is None:
        raise DirectoryQueryError('One of the fields is not available to you. Remove it and try again.')
    return found


def _text(value: Any, item: DirectoryField) -> str:
    text = value.strip() if isinstance(value, str) else ''
    if not text:
        raise DirectoryQueryError(f'Enter a value for {item.label}.')
    if len(text) > MAX_TEXT or '\x00' in text:
        raise DirectoryQueryError(f'The value for {item.label} is not valid.')
    return text


def _date(value: Any, item: DirectoryField) -> datetime.date:
    try:
        found = datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        found = None
    if found is None or not 1900 <= found.year <= 2200:
        raise DirectoryQueryError(f'Choose a valid date for {item.label}.')
    return found


def _number(value: Any, item: DirectoryField) -> Decimal:
    try:
        found = None if isinstance(value, bool) else Decimal(str(value).strip())
    except InvalidOperation:
        found = None
    if found is None or not found.is_finite() or abs(found) > _NUMBER_LIMIT:
        raise DirectoryQueryError(f'Enter a valid number for {item.label}.')
    paths = item.source.paths
    if paths and isinstance(model_field(paths[0]), IntegerField) and found != found.to_integral_value():
        raise DirectoryQueryError(f'Enter a whole number for {item.label}.')     # the ORM would silently cut 3.5 down to 3
    return found


def _range(value: Any, item: DirectoryField, read) -> tuple:
    if not isinstance(value, list) or len(value) != 2:
        raise DirectoryQueryError(f'Enter both ends of the range for {item.label}.')
    low, high = read(value[0], item), read(value[1], item)
    if low > high:
        raise DirectoryQueryError(f'The first value for {item.label} must not be greater than the second.')
    return low, high


def _choices(value: Any, item: DirectoryField) -> list[str]:
    if not isinstance(value, list) or not value or len(value) > MAX_CHOICES or not all(isinstance(entry, str) for entry in value):
        raise DirectoryQueryError(f'Choose at least one value for {item.label}.')
    if item.source.has_dynamic_choices:
        is_valid = all(len(entry) <= MAX_TEXT and '\x00' not in entry for entry in value)
    else:
        is_valid = set(value) <= {NOT_SET, *(key for key, _label in item.source.filter_choices)}
    if not is_valid:
        raise DirectoryQueryError(f'One of the values for {item.label} is not in the list.')
    return list(dict.fromkeys(value))


def _value_for(item: DirectoryField, op: str, value: Any) -> Any:
    if op in (IS_EMPTY, IS_NOT_EMPTY):
        return None
    if item.filter_kind == CHOICE:
        return _choices(value, item)
    if item.filter_kind == TEXT:
        return _text(value, item)
    read = _date if item.filter_kind == DATE else _number
    return _range(value, item, read) if op == 'between' else read(value, item)


def parse_filters(raw: Any, fields: Mapping[str, DirectoryField]) -> tuple[DirectoryFilter, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(entry, dict) for entry in raw):
        raise DirectoryQueryError('The filters are not valid.')
    if len(raw) > MAX_FILTERS:
        raise DirectoryQueryError(f'Use at most {MAX_FILTERS} filters.')
    found = []
    for entry in raw:
        item, op = known_field(fields, entry.get('field')), entry.get('op')
        if op not in OPERATORS.get(item.filter_kind, ()):
            raise DirectoryQueryError(f'{item.label} cannot be filtered that way.')
        found.append(DirectoryFilter(item, op, _value_for(item, op, entry.get('value'))))
    return tuple(found)


def parse_sort(raw: Any, fields: Mapping[str, DirectoryField]) -> DirectorySort | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get('direction', 'asc') not in ('asc', 'desc'):
        raise DirectoryQueryError('The sort is not valid.')
    item = known_field(fields, raw.get('field'))
    if not item.is_sortable:
        raise DirectoryQueryError(f'The list cannot be sorted by {item.label}.')
    return DirectorySort(item, is_descending=raw.get('direction') == 'desc')


# ── Building the query ─────────────────────────────────────────────────────────

def _any(source: Source, lookup: str, value: Any, paths: tuple[str, ...]) -> Q:
    found = Q()
    for path in paths:
        found |= Q(**{f'{path}__{lookup}': value})
    return found & source.where if source.where is not None else found


def _choice_condition(source: Source, values: list[str], paths: tuple[str, ...]) -> Q:
    if source.choice_q is not None:
        found = Q(pk__in=[])
        for value in values:
            if value != NOT_SET:
                found |= source.choice_q(value)
        return found
    wanted = [value == YES for value in values if value != NOT_SET] if source.is_yes_no else values
    found = _any(source, 'in', wanted, paths)
    if NOT_SET in values:
        found |= Q(**{f'{paths[0]}__isnull': True})
    return found


def _condition(source: Source, item: DirectoryFilter, paths: tuple[str, ...]) -> tuple[Q, bool]:
    """The condition to look for, and whether the filter wants the employees that do NOT meet it."""
    if item.op in (IS_EMPTY, IS_NOT_EMPTY):
        if source.empty_q is not None:
            return source.empty_q(), item.op == IS_NOT_EMPTY
        return _any(source, 'gt', '', paths), item.op == IS_EMPTY       # greater than '': neither blank nor missing
    if item.field.filter_kind == CHOICE:
        return _choice_condition(source, item.value, paths), item.op == 'is_not'
    if item.op in ('contains', 'not_contains'):
        return _any(source, 'icontains', item.value, paths), item.op == 'not_contains'
    if item.op == 'between':
        return _any(source, 'range', item.value, paths), False
    lookup = 'iexact' if item.field.filter_kind == TEXT else _LOOKUPS[item.op]
    return _any(source, lookup, item.value, paths), False


def refine(employees: QuerySet, filters: tuple[DirectoryFilter, ...], sort: DirectorySort | None = None) -> QuerySet:
    """`employees` narrowed by every filter and put in order. Each filter is its own subquery of employee ids, so filters on
    related records never multiply rows, and "is not" means "has no such record" rather than "has some other record"."""
    listed = employees
    for number, item in enumerate(filters):
        source, people = item.field.source, User.objects.all()
        paths = source.paths
        if source.expression is not None:
            paths = (f'directory_filter_{number}',)
            people = people.alias(**{paths[0]: source.expression(listed)})
        condition, is_negated = _condition(source, item, paths)
        matching = people.filter(condition).values('pk')
        employees = employees.exclude(pk__in=matching) if is_negated else employees.filter(pk__in=matching)
    return _in_order(employees, listed, sort)


def _in_order(employees: QuerySet, listed: QuerySet, sort: DirectorySort | None) -> QuerySet:
    if sort is None or sort.field.key == 'employee_id':
        return employees.order_by(*employee_id_order(descending=bool(sort and sort.is_descending)))
    source = sort.field.source
    if source.expression is not None:
        employees = employees.alias(directory_sort=source.expression(listed))
    value = F(source.paths[0]) if source.expression is None else F('directory_sort')
    if sort.field.filter_kind in (TEXT, CHOICE) and not source.is_yes_no:
        value = Lower(NullIf(value, Value('')))
    # People without a value come last either way; equal values keep the usual Employee ID order.
    ordered = value.desc(nulls_last=True) if sort.is_descending else value.asc(nulls_last=True)
    return employees.order_by(ordered, *employee_id_order())
