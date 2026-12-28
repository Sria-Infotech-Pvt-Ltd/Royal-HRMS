"""The Notifications settings catalog: switches registered by apps, per-item permission, all-or-nothing saves. Synthetic data only."""
from unittest import mock

from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, User
from apps.auto_attendance.services import rules
from apps.auto_attendance.tests_live_admin import LiveAdminBase
from apps.notifications import notification_switches as registry
from apps.notifications.models import NotificationSettings

URL = '/api/notifications/settings/catalog/'
OLD_URL = '/api/notifications/settings/'
SG = 'smart_geo_push_reminders'
SG_NOTICES = 'smart_geo_attendance_notices'
OLD_KEYS = ['is_leave_enabled', 'is_expense_enabled', 'is_separation_enabled', 'is_payroll_enabled', 'is_approval_enabled',
            'is_document_enabled', 'is_attendance_enabled', 'is_system_enabled']


def keys_of(response):
    return [s['key'] for g in response.json()['data']['groups'] for s in g['switches']]


def switch_of(response, key):
    return next(s for g in response.json()['data']['groups'] for s in g['switches'] if s['key'] == key)


class CatalogTests(LiveAdminBase):
    def setUp(self):
        super().setUp()
        rules.clear_cache()
        self.addCleanup(rules.clear_cache)

    def settings_edit_only(self):
        return mock.patch('core.permissions.has_perm', side_effect=lambda user, perm, **kw: perm == 'settings.edit')

    def patch(self, body, client=None):
        return (client or self.root).patch(URL, body, format='json')

    def test_unauthenticated_is_refused(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)
        self.assertEqual(APIClient().patch(URL, {}, format='json').status_code, 401)

    def test_catalog_lists_the_eight_old_switches_and_smart_geo(self):
        response = self.root.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(keys_of(response), OLD_KEYS + [SG_NOTICES, SG])
        group_names = [g['name'] for g in response.json()['data']['groups']]
        self.assertEqual(group_names, ['General', 'Smart Geo attendance'])
        smart = switch_of(response, SG)
        self.assertEqual([o['key'] for o in smart['options']], ['push_first_delay_minutes', 'push_repeat_minutes', 'push_max_per_day'])
        self.assertIn('configured', smart['status'])
        self.assertTrue(smart['canEdit'])

    def test_plain_user_does_not_see_smart_geo(self):
        self.assertNotIn(SG, keys_of(self.plain.get(URL)))

    def test_old_endpoint_is_unchanged(self):
        self.assertEqual(self.root.get(OLD_URL).json()['data']['is_leave_enabled'], True)
        response = self.root.patch(OLD_URL, {'is_leave_enabled': False}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(switch_of(self.root.get(URL), 'is_leave_enabled')['value'])

    def test_core_switch_saves_and_is_audited(self):
        self.assertEqual(self.patch({'changes': [{'key': 'is_payroll_enabled', 'value': False}]}).status_code, 200)
        self.assertFalse(NotificationSettings.objects.get(user=self.boss).is_payroll_enabled)
        self.assertTrue(AuditLog.objects.filter(action='notification_setting_changed', object_id='is_payroll_enabled').exists())

    def test_settings_edit_only_user_sees_smart_geo_locked_and_cannot_change_it(self):
        with self.settings_edit_only():
            self.assertFalse(switch_of(self.plain.get(URL), SG)['canEdit'])
            response = self.patch({'changes': [{'key': SG, 'value': True}]}, self.plain)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['data']['switch'], SG)
        self.assertFalse(rules.get('push_reminders_enabled'))

    def test_branch_limited_manager_cannot_change_it(self):
        with self.manage_only():
            self.assertFalse(switch_of(self.plain.get(URL), SG)['canEdit'])
            self.assertEqual(self.patch({'changes': [{'key': SG, 'value': True}]}, self.plain).status_code, 403)
        self.assertFalse(rules.get('push_reminders_enabled'))

    def test_all_branch_manager_flips_it_and_it_is_audited(self):
        response = self.patch({'changes': [{'key': SG, 'value': True}]})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(rules.get('push_reminders_enabled'))
        self.assertTrue(switch_of(response, SG)['value'])
        self.assertTrue(AuditLog.objects.filter(action='auto_attendance_rules_changed').exists())

    def test_options_are_validated_against_their_range(self):
        for value in (0, 121, 'x', True):
            body = {'options': [{'switch': SG, 'key': 'push_first_delay_minutes', 'value': value}]}
            self.assertEqual(self.patch(body).status_code, 400, value)
        ok = self.patch({'options': [{'switch': SG, 'key': 'push_first_delay_minutes', 'value': 9}]})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(rules.get('push_first_delay_minutes'), 9)

    def test_nothing_is_saved_when_one_item_is_refused(self):
        body = {'changes': [{'key': SG, 'value': True}, {'key': 'is_leave_enabled', 'value': False}],
                'options': [{'switch': SG, 'key': 'push_max_per_day', 'value': 999}]}
        self.assertEqual(self.patch(body).status_code, 400)
        self.assertFalse(rules.get('push_reminders_enabled'))
        self.assertFalse(NotificationSettings.objects.filter(user=self.boss, is_leave_enabled=False).exists())

    def test_a_failure_while_saving_rolls_back_earlier_items(self):
        body = {'changes': [{'key': 'is_leave_enabled', 'value': False}],
                'options': [{'switch': SG, 'key': 'push_max_per_day', 'value': 5}]}
        with mock.patch.object(rules, 'update_rules', side_effect=RuntimeError('boom')):
            self.assertEqual(self.patch(body).status_code, 400)
        self.assertFalse(NotificationSettings.objects.filter(user=self.boss, is_leave_enabled=False).exists())

    def test_unknown_keys_are_refused(self):
        self.assertEqual(self.patch({'changes': [{'key': 'nope', 'value': True}]}).status_code, 400)
        self.assertEqual(self.patch({'options': [{'switch': SG, 'key': 'nope', 'value': 1}]}).status_code, 400)

    def test_a_future_app_can_register_its_own_switch(self):
        store = {'on': False}
        extra = registry.Switch(key='demo_switch', group='Demo', label='Demo', description='d', icon='ti-bell',
                                get=lambda user: store['on'], set=lambda user, value, ip: store.update(on=value))
        with mock.patch.object(registry, '_providers', list(registry._providers) + [lambda: [extra]]):
            self.assertIn('demo_switch', keys_of(self.root.get(URL)))
            self.assertEqual(self.patch({'changes': [{'key': 'demo_switch', 'value': True}]}).status_code, 200)
        self.assertTrue(store['on'])

    def test_status_never_exposes_paths(self):
        with self.settings(AUTO_ATTENDANCE_FCM_PROJECT_ID='p', AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE='/secret/key.json'):
            body = self.root.get(URL).content.decode()
        self.assertNotIn('/secret', body)
