"""
Per-request role-permission memo (core.permissions.role_holds /
RequestPermissionMemoMiddleware).

has_perm() used to run one query per call — list screens called it once per
row. During a read-only request each role's codenames are now loaded once.
These tests pin down: identical answers, one query per role per GET, no memo
for writes or outside requests, a permission change inside the request drops
the memo, and the memo never outlives its request.
"""
from __future__ import annotations

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import Permission, RolePermission
from apps.accounts.tests import _login
from core import permissions as perms
from core.permissions import RequestPermissionMemoMiddleware, can_edit_settings, has_perm, role_holds

def _data_queries(ctx) -> int:
    """Captured statements other than django-tenants' per-cursor `SET search_path`
    (how often that runs depends on cursor reuse, not on the code under test)."""
    return sum(1 for q in ctx.captured_queries if not q['sql'].lstrip().upper().startswith('SET '))


CODENAMES = ('settings.edit', 'settings.view', 'employees.view', 'attendance.view', 'attendance.create',
             'leave.approve', 'announcements.edit', 'does.not_exist')


def _in_request(method, fn):
    """Run fn() inside RequestPermissionMemoMiddleware for a `method` request."""
    out = {}

    def view(request):
        out['value'] = fn()
        return 'response'

    RequestPermissionMemoMiddleware(view)(RequestFactory().generic(method, '/x/'))
    return out['value']


class RolePermissionMemoTests(TestCase):
    def setUp(self):
        self.admin_role = make_role('pm_admin', permission_codenames=['settings.edit', 'settings.view'])
        self.hr_role = make_role('pm_hr', permission_codenames=['employees.view', 'attendance.view',
                                                                 'attendance.create', 'leave.approve'])
        self.branch_role = make_role('pm_branch', permission_codenames=['settings.edit', 'employees.view'])
        self.branch_role.can_manage_branch = True
        self.branch_role.save()
        self.users = [
            make_user('pm.admin@test.com', role=self.admin_role, employee_id='PM1'),
            make_user('pm.hr@test.com', role=self.hr_role, employee_id='PM2'),
            make_user('pm.branch@test.com', role=self.branch_role, employee_id='PM3', branch='North'),
            make_user('pm.norole@test.com', role=None, employee_id='PM4'),
            make_user('pm.super@test.com', role=None, employee_id='PM5', is_superuser=True),
        ]

    def test_answers_are_identical_with_and_without_the_memo(self):
        for user in self.users:
            plain = [(c, has_perm(user, c)) for c in CODENAMES] + [('edit_settings', can_edit_settings(user))]
            memo = _in_request('GET', lambda u=user: [(c, has_perm(u, c)) for c in CODENAMES]
                               + [('edit_settings', can_edit_settings(u))])
            self.assertEqual(memo, plain, user.email)

    def test_one_query_per_role_during_a_get(self):
        user = self.users[1]
        user.role  # loaded before counting

        def many_checks():
            with CaptureQueriesContext(connection) as ctx:
                for _ in range(5):
                    for c in CODENAMES:
                        has_perm(user, c)
            return _data_queries(ctx)

        self.assertEqual(_in_request('GET', many_checks), 1)
        self.assertEqual(_in_request('HEAD', many_checks), 1)

    def test_no_memo_for_writes_or_outside_requests(self):
        user = self.users[1]
        user.role

        def two_checks():
            with CaptureQueriesContext(connection) as ctx:
                has_perm(user, 'leave.approve')
                has_perm(user, 'leave.approve')
            return _data_queries(ctx)

        for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            self.assertEqual(_in_request(method, two_checks), 2, method)
        self.assertEqual(two_checks(), 2)

    def test_permission_change_inside_the_request_is_seen(self):
        user = self.users[1]

        def grant_then_check():
            before = has_perm(user, 'announcements.edit')
            perm, _ = Permission.objects.get_or_create(codename='announcements.edit',
                                                       defaults={'module': 'announcements', 'action': 'edit'})
            rp = RolePermission.objects.create(role=self.hr_role, permission=perm)
            granted = has_perm(user, 'announcements.edit')
            rp.delete()
            revoked = has_perm(user, 'announcements.edit')
            return before, granted, revoked

        self.assertEqual(_in_request('GET', grant_then_check), (False, True, False))

    def test_memo_does_not_outlive_the_request(self):
        def boom():
            self.assertIsNotNone(perms._ROLE_CODENAMES_MEMO.get())
            raise RuntimeError('view failed')

        with self.assertRaises(RuntimeError):
            _in_request('GET', boom)
        self.assertIsNone(perms._ROLE_CODENAMES_MEMO.get())
        _in_request('GET', lambda: role_holds(self.hr_role, 'leave.approve'))
        self.assertIsNone(perms._ROLE_CODENAMES_MEMO.get())

    def test_async_mode_memo_reaches_the_sync_view_thread(self):
        """Under ASGI (daphne) the middleware runs async; the sync view runs via
        sync_to_async and must see the same memo."""
        from asgiref.sync import async_to_sync, sync_to_async
        user = self.users[1]
        user.role

        def checks():
            with CaptureQueriesContext(connection) as ctx:
                answers = [has_perm(user, c) for c in CODENAMES for _ in range(3)]
            return answers, _data_queries(ctx)

        async def view(request):
            return await sync_to_async(checks)()

        async def run(method):
            mw = RequestPermissionMemoMiddleware(view)
            return await mw(RequestFactory().generic(method, '/x/'))

        answers, queries = async_to_sync(run)('GET')
        self.assertEqual(queries, 1)
        self.assertEqual(answers, [has_perm(user, c) for c in CODENAMES for _ in range(3)])
        _, write_queries = async_to_sync(run)('POST')
        self.assertEqual(write_queries, len(CODENAMES) * 3)
        self.assertIsNone(perms._ROLE_CODENAMES_MEMO.get())

    def test_memo_is_keyed_by_tenant_schema(self):
        def check():
            role_holds(self.hr_role, 'leave.approve')
            return set(perms._ROLE_CODENAMES_MEMO.get())

        self.assertEqual(_in_request('GET', check), {(connection.schema_name, self.hr_role.pk)})

    def test_real_get_request_checks_each_role_once(self):
        """Announcements list: can_edit used to query has_perm once per row."""
        from apps.announcements.models import Announcement
        role = make_role('pm_viewer', permission_codenames=['announcements.view'])
        viewer = make_user('pm.viewer@test.com', role=role, employee_id='PM6')
        client = APIClient()
        _login(client, viewer.email)

        def count():
            with CaptureQueriesContext(connection) as ctx:
                resp = client.get(reverse('announcement-list-create'), {'page_size': 50})
            self.assertEqual(resp.status_code, 200)
            return _data_queries(ctx)

        Announcement.objects.create(title='a', body='b', category='general', posted_by=self.users[0])
        count()                                          # warm-up: first-call caches
        one = count()
        for i in range(12):
            Announcement.objects.create(title=f'a{i}', body='b', category='general', posted_by=self.users[0])
        self.assertEqual(count(), one)
