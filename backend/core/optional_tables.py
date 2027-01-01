"""
Tables that may not exist yet: the code of a feature can be installed before its migration is applied. Until then the feature says it
waits for a database update, and everything else keeps working.
"""
from __future__ import annotations

import time

from django.db import connection
from django.db.models.deletion import CASCADE, SET_NULL

WAITING_FOR_DATABASE = 'This feature is waiting for a database update. Ask your administrator to apply the pending migrations.'
_RECHECK_SECONDS = 30
_present: set[str] = set()
_missing_since_check: dict[str, float] = {}


def has_table(model) -> bool:
    """Whether the model's table exists. A table that exists is asked for once; a missing one is looked for again every half minute."""
    table = model._meta.db_table
    if table in _present:
        return True
    if time.monotonic() - _missing_since_check.get(table, float('-inf')) < _RECHECK_SECONDS:
        return False
    with connection.cursor() as cursor:
        cursor.execute('SELECT to_regclass(%s) IS NOT NULL', [f'"{table}"'])
        is_present = bool(cursor.fetchone()[0])
    if is_present:
        _present.add(table)
        _missing_since_check.pop(table, None)
    else:
        _missing_since_check[table] = time.monotonic()
    return is_present


# on_delete rules for the relations of such a table: deleting the related row must not ask a table that is not there.

def cascade_when_present(collector, field, sub_objs, using) -> None:
    if has_table(field.model):
        CASCADE(collector, field, sub_objs, using)


def set_null_when_present(collector, field, sub_objs, using) -> None:
    if has_table(field.model):
        SET_NULL(collector, field, sub_objs, using)


cascade_when_present.lazy_sub_objs = True
set_null_when_present.lazy_sub_objs = True
