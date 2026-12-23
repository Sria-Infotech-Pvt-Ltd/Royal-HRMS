"""One order for every list of employees: by Employee ID, lowest first.

IDs are text and differ in length (permanent 9000042, other types 10000073), so plain text order would put 10000073 before
9000042. Shorter IDs come first, then text order, which is number order for numeric IDs. People without an ID come last,
in name order.
"""
from __future__ import annotations

from django.db.models import F, Value
from django.db.models.functions import Length, NullIf


def employee_id_order(path: str = '', *, descending: bool = False) -> list:
    """Arguments for order_by(). `path` leads to the employee from the listed model: '' for User, 'employee' for a record with
    an employee foreign key."""
    prefix = f'{path}__' if path else ''
    code = NullIf(F(f'{prefix}employee_id'), Value(''))
    keys = [Length(code), code]
    ordered = [key.desc(nulls_last=True) if descending else key.asc(nulls_last=True) for key in keys]
    return [*ordered, F(f'{prefix}full_name').asc()]
