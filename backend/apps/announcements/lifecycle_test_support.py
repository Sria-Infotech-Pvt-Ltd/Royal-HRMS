"""Shared helpers for the announcement lifecycle tests (not a test module itself). Synthetic people only (@example.com)."""
from __future__ import annotations

import datetime

from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import OrgUnit, Placement, Position, User
from apps.announcements.attachment_test_support import make_employee, make_poster, unique
from apps.announcements.models import Announcement
from apps.branch.models import Branch, City, State

LIST_URL = '/api/announcements/'
MANAGE_URL = '/api/announcements/manage/'

__all__ = [
    'LIST_URL', 'MANAGE_URL', 'api', 'bell_items', 'branch', 'draft', 'make_employee', 'make_poster', 'make_reader_with',
    'place', 'unique', 'url',
]


def api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def url(announcement_id: int, action: str = '') -> str:
    return f'{LIST_URL}{announcement_id}/{action + "/" if action else ""}'


def branch() -> Branch:
    state = State.objects.create(name=unique('State'), code=unique('S')[:10])
    city = City.objects.create(name=unique('City'), state=state)
    return Branch.objects.create(branch_code=unique('BR'), branch_name=unique('Branch'), address='x', state=state, city=city)


def place(user: User, unit: OrgUnit) -> None:
    position = Position.objects.create(org_unit=unit, title=unique('Seat'), grade='L1')
    Placement.objects.create(position=position, employee=user, effective_from=datetime.date(2020, 1, 1))


def make_reader_with(*codenames: str) -> User:
    """An onboarded employee holding exactly these permissions (none = a plain employee)."""
    role = make_role(unique('role'), permission_codenames=list(codenames)) if codenames else None
    user = make_user(f'{unique("user")}@example.com', role=role, employee_id=unique('ANN'))
    User.objects.filter(pk=user.pk).update(onboarding_status='complete')
    user.refresh_from_db()
    return user


def draft(posted_by: User | None = None, **fields) -> Announcement:
    values = {'title': unique('Notice '), 'body': 'Body text', 'category': 'general', 'visibility': 'all', 'posted_by': posted_by}
    values.update(fields)
    return Announcement.objects.create(**values)


def bell_items(announcement: Announcement):
    from apps.announcements.services_publish import announcement_notifications

    return announcement_notifications(announcement.id)
