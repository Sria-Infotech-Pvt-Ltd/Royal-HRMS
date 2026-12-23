from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog


class EmployeeAuditTrailTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.employee = make_user(
            'audit-employee@test.com',
            employee_id='EMP-AUDIT-01',
            branch='Mumbai HQ',
        )
        self.client.force_authenticate(user=self.employee)

    def test_self_audit_trail_returns_actor_details(self):
        response = self.client.get(
            reverse('employee-audit-trail', args=[self.employee.employee_id]),
        )

        self.assertEqual(response.status_code, 200)
        rows = response.data['data']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['actor_name'], self.employee.full_name)
        self.assertEqual(rows[0]['actor_email'], self.employee.email)
        self.assertEqual(AuditLog.objects.filter(
            user=self.employee,
            action='profile_viewed_self',
            object_id=str(self.employee.id),
        ).count(), 1)

    def test_audit_log_list_returns_actor_details(self):
        role = make_role('audit_viewer', permission_codenames=['audit.view'])
        viewer = make_user(
            'audit-viewer@test.com',
            role=role,
            employee_id='EMP-AUDIT-02',
            branch='Mumbai HQ',
        )
        AuditLog.objects.create(
            user=self.employee,
            action='employee_updated',
            module='employees',
            object_id=str(self.employee.id),
            branch='Mumbai HQ',
        )
        self.client.force_authenticate(user=viewer)

        response = self.client.get(reverse('audit-log-list'))

        self.assertEqual(response.status_code, 200)
        rows = response.data['data']['results']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['actor_name'], self.employee.full_name)
        self.assertEqual(rows[0]['actor_role'], self.employee.designation or None)


class AuditLogNullActorAndTargetTests(TestCase):
    """UAT bug: GET /settings/audit/ and GET /employees/<id>/audit-trail/
    both 500'd. The real crash (AuditLogSerializer.get_actor_role doing
    obj.user.role.display_name -- Role has since been removed from the
    schema entirely, and even before that, obj.user.role could be None)
    is already fixed, but there was no test locking it in. These cover
    every shape of row these two endpoints must render without crashing:
    a null actor, an actor with no designation set, several different
    module/action event types in the same page, and a blank object_id
    (e.g. a login event with no "about" record at all)."""

    def setUp(self):
        self.client = APIClient()
        self.employee = make_user(
            'audit-target@test.com', employee_id='EMP-AUDIT-03', branch='Mumbai HQ',
        )
        # settings.edit too -- several seeded rows below are branch-less
        # (system/login events), which a branch-scoped viewer correctly
        # cannot see (AuditLogListView's own branch filter, working as
        # intended); org-wide visibility is what these tests need to
        # compare every seeded row shape against the same response.
        self.viewer_role = make_role(
            'audit_viewer_mixed',
            permission_codenames=['audit.view', 'employees.view_sensitive', 'settings.edit'],
        )
        self.viewer = make_user(
            'audit-viewer-mixed@test.com', role=self.viewer_role,
            employee_id='EMP-AUDIT-04', branch='Mumbai HQ',
        )

    def _seed_mixed_events(self):
        # Null actor -- a system-triggered event, or one whose user row was
        # later deleted (the FK is SET_NULL for exactly this reason).
        AuditLog.objects.create(
            user=None, action='scheduled_cleanup', module='platform_core',
            object_id='', branch='',
        )
        # A real actor with no designation set at all.
        actor_no_designation = make_user(
            'audit-no-designation@test.com', employee_id='EMP-AUDIT-05',
            branch='Mumbai HQ', designation='',
        )
        AuditLog.objects.create(
            user=actor_no_designation, action='login', module='accounts',
            object_id='', branch='',
        )
        # Blank object_id -- no "about" target at all (login/logout shape).
        AuditLog.objects.create(
            user=self.viewer, action='login', module='accounts',
            object_id='', branch='',
        )
        # A real "about this employee" event, different module/action.
        AuditLog.objects.create(
            user=self.viewer, action='sensitive_reveal', module='employees',
            object_id=str(self.employee.id), changes={'fields': ['pan_number']},
            branch='Mumbai HQ',
        )
        AuditLog.objects.create(
            user=self.viewer, action='employee_updated', module='employees',
            object_id=str(self.employee.id), branch='Mumbai HQ',
        )

    def test_audit_log_list_renders_every_row_shape_without_crashing(self):
        self._seed_mixed_events()
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(reverse('audit-log-list'))

        self.assertEqual(response.status_code, 200, response.data)
        rows = response.data['data']['results']
        self.assertGreaterEqual(len(rows), 5)

        by_action = {row['action']: row for row in rows}
        self.assertEqual(by_action['scheduled_cleanup']['actor_name'], 'System')
        self.assertIsNone(by_action['scheduled_cleanup']['actor_email'])
        self.assertIsNone(by_action['scheduled_cleanup']['actor_role'])

        login_rows = [r for r in rows if r['action'] == 'login']
        no_designation_row = next(r for r in login_rows if r['actor_email'] == 'audit-no-designation@test.com')
        self.assertIsNone(no_designation_row['actor_role'])

        # Multiple distinct module/action combinations all render fine together.
        modules = {row['module'] for row in rows}
        self.assertIn('employees', modules)
        self.assertIn('accounts', modules)
        self.assertIn('platform_core', modules)

    def test_employee_audit_trail_renders_null_actor_rows_without_crashing(self):
        AuditLog.objects.create(
            user=None, action='bulk_import_created', module='employees',
            object_id=str(self.employee.id), branch='Mumbai HQ',
        )
        AuditLog.objects.create(
            user=self.viewer, action='sensitive_reveal', module='employees',
            object_id=str(self.employee.id), changes={'fields': ['pan_number']},
            branch='Mumbai HQ',
        )
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            reverse('employee-audit-trail', args=[self.employee.employee_id]),
        )

        self.assertEqual(response.status_code, 200, response.data)
        rows = response.data['data']
        actions = {row['action'] for row in rows}
        self.assertIn('bulk_import_created', actions)
        self.assertIn('sensitive_reveal', actions)
        null_actor_row = next(r for r in rows if r['action'] == 'bulk_import_created')
        self.assertEqual(null_actor_row['actor_name'], 'System')
        self.assertIsNone(null_actor_row['actor_email'])
        self.assertIsNone(null_actor_row['actor_role'])

    def test_sensitive_reveal_appears_in_employee_audit_trail(self):
        # UAT-038 knock-on: the reveal action must actually show up here,
        # which only requires the endpoint itself not crashing AND the
        # frontend refetching -- this covers the backend half.
        self.client.force_authenticate(user=self.viewer)
        reveal = self.client.post(
            reverse('employee-reveal-sensitive', args=[self.employee.employee_id]),
            {'fields': ['pan_number']}, format='json',
        )
        self.assertEqual(reveal.status_code, 200, reveal.data)

        trail = self.client.get(
            reverse('employee-audit-trail', args=[self.employee.employee_id]),
        )
        self.assertEqual(trail.status_code, 200, trail.data)
        actions = {row['action'] for row in trail.data['data']}
        self.assertIn('sensitive_reveal', actions)


class SwitchAuditVisibilityTests(TestCase):
    """audit.view holders without settings.edit also see the branch-less Face ID / voice switch-change rows, and no
    other branch-less row and no other branch's row."""

    def setUp(self):
        from apps.attendance import services_face_switches as face_switches
        from apps.voice_commands import assistant_switches as voice_switches

        self.client = APIClient()
        actor = make_user('switch-actor@test.com', branch='Mumbai HQ')

        def log(action, module, branch=''):
            return AuditLog.objects.create(user=actor, action=action, module=module, branch=branch)

        self.face = log(face_switches.AUDIT_ACTION, face_switches.AUDIT_MODULE)
        self.voice = log(voice_switches.AUDIT_ACTION, voice_switches.AUDIT_MODULE, branch=None)
        self.own_branch = log('employee_updated', 'employees', branch='Pune')
        self.company_wide = log('settings_updated', 'settings')
        self.other_branch = log('employee_updated', 'employees', branch='Mumbai HQ')
        # Same action name under another module, and a switch row stamped with another branch: neither is the exception.
        self.lookalike = log(face_switches.AUDIT_ACTION, 'settings')
        self.switch_other_branch = log(face_switches.AUDIT_ACTION, face_switches.AUDIT_MODULE, branch='Mumbai HQ')

    def _visible_ids(self, user, **params):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse('audit-log-list'), params)
        self.assertEqual(response.status_code, 200, response.data)
        return {str(row['id']) for row in response.data['data']['results']}

    def test_audit_viewer_sees_switch_rows_and_own_branch_only(self):
        viewer = make_user('switch-viewer@test.com', role=make_role('switch_viewer', permission_codenames=['audit.view']), branch='Pune')
        visible = self._visible_ids(viewer)
        self.assertEqual(visible, {str(row.id) for row in (self.face, self.voice, self.own_branch)})

    def test_audit_viewer_without_branch_sees_only_switch_rows(self):
        viewer = make_user('switch-nobranch@test.com', role=make_role('switch_nobranch', permission_codenames=['audit.view']))
        self.assertEqual(self._visible_ids(viewer), {str(self.face.id), str(self.voice.id)})

    def test_filters_still_apply_to_switch_rows(self):
        viewer = make_user('switch-filter@test.com', role=make_role('switch_filter', permission_codenames=['audit.view']), branch='Pune')
        self.assertEqual(self._visible_ids(viewer, module='voice'), {str(self.voice.id)})

    def test_settings_edit_holder_still_sees_everything(self):
        admin = make_user('switch-admin@test.com', role=make_role('switch_admin', permission_codenames=['audit.view', 'settings.edit']))
        self.assertEqual(len(self._visible_ids(admin, page_size=100)), AuditLog.objects.count())

    def test_without_audit_view_is_forbidden(self):
        self.client.force_authenticate(user=make_user('switch-none@test.com', branch='Pune'))
        self.assertEqual(self.client.get(reverse('audit-log-list')).status_code, 403)


class AuditLogActorPhotoTests(TestCase):
    def setUp(self):
        from apps.accounts.models import User
        self.client = APIClient()
        role = make_role('audit_viewer_photo', permission_codenames=['audit.view', 'settings.edit'])
        self.viewer = make_user('audit-photo-viewer@test.com', role=role, employee_id='EMP-AP-01', branch='Mumbai HQ')
        self.pictured = make_user('audit-photo-a@test.com', employee_id='EMP-AP-02', branch='Mumbai HQ')
        self.plain = make_user('audit-photo-b@test.com', employee_id='EMP-AP-03', branch='Mumbai HQ')
        User.objects.filter(pk=self.pictured.pk).update(profile_photo='profile_photos/ap02.png')
        self.client.force_authenticate(user=self.viewer)

    def add_rows(self, count):
        for index in range(count):
            for actor in (self.pictured, self.plain, None):
                AuditLog.objects.create(user=actor, action=f'a_{index}', module='employees', object_id='x', branch='Mumbai HQ')

    def test_actor_photo_link_for_people_with_one_null_for_others_and_system(self):
        self.add_rows(1)
        rows = self.client.get(reverse('audit-log-list'), {'object_id': 'x'}).data['data']['results']
        by_name = {row['actor_email'] or 'System': row['actor_photo_url'] for row in rows}
        self.assertIn('ap02.png', by_name[self.pictured.email])
        self.assertIsNone(by_name[self.plain.email])
        self.assertIsNone(by_name['System'])

    def test_queries_do_not_grow_with_the_number_of_rows(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def total():
            with CaptureQueriesContext(connection) as queries:
                self.client.get(reverse('audit-log-list'), {'object_id': 'x'})
            return len(queries)
        self.add_rows(1)
        small = total()
        self.add_rows(8)
        self.assertEqual(small, total())
