"""How one Employee Directory field is read, and where it is stored so that it can also be filtered and sorted.

A Source is what every field in services_employee_export_fields is built from. Give it a model path and everything else follows
from the model: the operators offered, the choices of a dropdown, whether it may be sorted, and that an encrypted number is
masked on screen. Only computed values (department, status, the current salary ...) need an expression of their own.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from django.db import models
from django.db.models import Q

from apps.accounts.models import EmployeeProfile, User
from core.encrypted_fields import EncryptedCharField

TEXT = 'text'
CHOICE = 'choice'
DATE = 'date'
NUMBER = 'number'
PRESENCE = 'presence'        # only "is empty" / "is not empty": encrypted numbers cannot be searched
NO_FILTER = 'none'

YES, NO = 'yes', 'no'
YES_NO_CHOICES = ((YES, 'Yes'), (NO, 'No'))


@dataclass
class DirectoryRow:
    user: User
    data: dict                         # views.shared._employee_dict(user)
    profile: EmployeeProfile | None
    salary: Any = None                 # the current EmployeeSalaryConfig
    skills: dict | None = None


@dataclass(frozen=True)
class Source:
    read: Callable[[DirectoryRow], Any]
    paths: tuple[str, ...] = ()                       # model lookups from User; a value matching any of them matches
    where: Q | None = None                            # which related records count (e.g. primary skills only)
    expression: Callable[[models.QuerySet], Any] | None = None    # a computed value, given the employees being listed
    kind: str = ''                                    # worked out from the model field when blank
    choices: tuple[tuple[str, str], ...] = ()
    has_dynamic_choices: bool = False                 # the dropdown lists the values in use among the viewer's employees
    choice_q: Callable[[str], Q] | None = None        # what one dropdown value means, when it is not a plain value
    empty_q: Callable[[], Q] | None = None
    prefetch: tuple[str, ...] = ()                    # related records `read` needs

    @property
    def is_multiple(self) -> bool:
        """Several records per employee (education, skills ...): a filter asks whether ANY of them matches."""
        return bool(self.paths) and _is_multiple(self.paths[0])

    @property
    def is_encrypted(self) -> bool:
        return bool(self.paths) and isinstance(model_field(self.paths[0]), EncryptedCharField)

    @property
    def filter_kind(self) -> str:
        if self.kind:
            return self.kind
        return _kind_of(model_field(self.paths[0])) if self.paths else NO_FILTER

    @property
    def is_yes_no(self) -> bool:
        return not self.choices and bool(self.paths) and isinstance(model_field(self.paths[0]), models.BooleanField)

    @property
    def filter_choices(self) -> tuple[tuple[str, str], ...]:
        if self.choices or self.filter_kind != CHOICE:
            return self.choices
        if self.is_yes_no:
            return YES_NO_CHOICES
        if self.paths:
            return tuple((str(value), str(label)) for value, label in (model_field(self.paths[0]).choices or ()) if value not in ('', None))
        return ()

    @property
    def is_sortable(self) -> bool:
        if self.filter_kind in (NO_FILTER, PRESENCE) or self.is_multiple or self.choice_q is not None:
            return False
        return self.expression is not None or len(self.paths) == 1


@lru_cache(maxsize=None)
def model_field(path: str) -> models.Field:
    model, found = User, None
    for part in path.split('__'):
        found = model._meta.get_field(part)
        model = found.related_model or model
    return found


@lru_cache(maxsize=None)
def _is_multiple(path: str) -> bool:
    model = User
    for part in path.split('__'):
        found = model._meta.get_field(part)
        if found.one_to_many or found.many_to_many:
            return True
        model = found.related_model or model
    return False


def _kind_of(found: models.Field) -> str:
    if isinstance(found, EncryptedCharField):
        return PRESENCE
    if isinstance(found, models.BooleanField) or found.choices:
        return CHOICE
    if isinstance(found, models.DateField):
        return DATE
    if isinstance(found, (models.IntegerField, models.DecimalField)):
        return NUMBER
    return TEXT


# ── The usual places a value comes from ────────────────────────────────────────

def from_user(name: str) -> Source:
    return Source(lambda row: getattr(row.user, name), (name,))


def from_user_choice(name: str) -> Source:
    return Source(lambda row: getattr(row.user, f'get_{name}_display')(), (name,))


def from_profile(name: str) -> Source:
    return Source(lambda row: getattr(row.profile, name) if row.profile else None, (f'profile__{name}',))


def from_profile_choice(name: str) -> Source:
    return Source(lambda row: getattr(row.profile, f'get_{name}_display')() if row.profile else None, (f'profile__{name}',))


def from_person(key: str, relation: str) -> Source:
    """A colleague linked to the employee (HR partner ...), by name."""
    return Source(lambda row: (row.data.get(key) or {}).get('name'), (f'{relation}__full_name',))


def joined(values) -> str:
    """Several records in one cell, in the same order in every column ('-' keeps the place of a missing value)."""
    texts = [str(value).strip() if value not in (None, '') else '' for value in values]
    return ' | '.join(text or '-' for text in texts) if any(texts) else ''


def from_records(relation: str, column: str, read: Callable[[Any], Any], *, prefetch: str = '') -> Source:
    return Source(
        lambda row: joined(read(record) for record in getattr(row.user, relation).all()),
        (f'{relation}__{column}',), prefetch=(prefetch or relation,),
    )


# ── Masking ────────────────────────────────────────────────────────────────────

_VISIBLE_DIGITS = 4


def masked(value: Any) -> str:
    """All but the last four characters hidden; a short value is hidden completely."""
    text = str(value or '')
    if not text:
        return ''
    return '••••' + (text[-_VISIBLE_DIGITS:] if len(text) > _VISIBLE_DIGITS * 2 - 1 else '')
