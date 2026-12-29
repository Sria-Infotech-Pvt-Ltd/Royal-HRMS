"""Shared people, seats and API calls for the position change tests: one user per role of the workflow."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import OrgUnit, Position, PositionChangeRequest, User
from apps.accounts.services_placement import assign_position

BRANCH = 'North Branch'
OTHER_BRANCH = 'South Branch'
HR_KEYS = ['employees.view', 'employees.edit', 'employees.approve']


class PositionChangeTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        """Built once per test class; every test gets its own copy and its own rolled-back transaction."""
        cls.today = timezone.localdate()
        cls.since = cls.today - timedelta(days=60)
        cls.old_unit = OrgUnit.objects.create(name='Delivery Unit')
        cls.new_unit = OrgUnit.objects.create(name='Platform Unit')
        cls.old_seat = cls.seat(cls.old_unit, 'Software Engineer')
        cls.new_seat = cls.seat(cls.new_unit, 'Senior Engineer')

        cls.manager = cls.person('manager', team=True, keys=['employees.view'])
        cls.other_manager = cls.person('manager2', team=True, keys=['employees.view'])
        cls.hr = cls.person('hr', keys=HR_KEYS)
        cls.second_hr = cls.person('hr2', keys=HR_KEYS)
        cls.foreign_hr = cls.person('hr3', keys=HR_KEYS, branch=OTHER_BRANCH)
        cls.admin = cls.person('admin', keys=['employees.view', 'settings.edit'])
        cls.colleague = cls.person('colleague')
        cls.employee = cls.person('employee', reporting_manager=cls.manager)
        assign_position(cls.employee, cls.old_seat, effective_from=cls.since)
        cls.employee.refresh_from_db()

    def setUp(self):
        # Without a broker Celery runs the phone notice inline, and config/celery.py closes "stale" connections around every task:
        # inside a TestCase that would end the test's own transaction.
        keep_connection = mock.patch('django.db.close_old_connections')
        keep_connection.start()
        self.addCleanup(keep_connection.stop)
        cache.clear()

    @classmethod
    def person(cls, name: str, *, keys=None, team=False, branch=BRANCH, **extra) -> User:
        role = make_role(f'pc_{name}', permission_codenames=keys, can_manage_team=team) if keys or team else None
        number = f'PC{User.objects.count():04d}'
        return make_user(f'{name}@example.com', role=role, full_name=f'{name.title()} Person', employee_id=number, branch=branch, **extra)

    @classmethod
    def seat(cls, unit: OrgUnit, title: str, **extra) -> Position:
        return Position.objects.create(org_unit=unit, title=title, grade='L3', **extra)

    # ── API ───────────────────────────────────────────────────────────────────
    def api(self, user: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def fields(self, **overrides) -> dict:
        return {
            'employee': self.employee.employee_id, 'new_position': str(self.new_seat.pk), 'change_type': 'promotion',
            'effective_date': self.today.isoformat(), 'reason': 'Ready for more responsibility', **overrides,
        }

    def draft(self, actor: User | None = None, **overrides):
        return self.api(actor or self.manager).post('/api/position-changes/', self.fields(**overrides), format='json')

    def step(self, actor: User, change_id: str, name: str, body: dict | None = None):
        return self.api(actor).post(f'/api/position-changes/{change_id}/{name}/', body or {}, format='json')

    def submitted(self, actor: User | None = None, **overrides) -> PositionChangeRequest:
        actor = actor or self.manager
        saved = self.draft(actor, **overrides)
        self.assertEqual(saved.status_code, 201, saved.content)
        change_id = saved.json()['data']['id']
        with self.captureOnCommitCallbacks(execute=True):
            response = self.step(actor, change_id, 'submit')
        self.assertEqual(response.status_code, 200, response.content)
        return PositionChangeRequest.objects.get(pk=change_id)

    def approve(self, change: PositionChangeRequest, actor: User | None = None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.step(actor or self.hr, change.pk, 'approve')

    def current_seat_id(self, employee: User | None = None):
        from core.access import current_seat

        seat = current_seat(employee or self.employee)
        return seat.pk if seat else None
