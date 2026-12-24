"""Requirements HR creates themselves: permissions, who they apply to, the employee's confirmation, waivers and the gate."""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.attendance import services_requirements as requirements
from apps.attendance.models import (
    AttendanceCustomRequirement,
    AttendanceRequirement,
    AttendanceRequirementConfirmation,
)
from apps.branch.models import Branch, City, State


def _branch(code: str, name: str) -> Branch:
    state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
    city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
    return Branch.objects.get_or_create(branch_code=code, defaults={'branch_name': name, 'state': state, 'city': city})[0]

BASE = '/api/attendance/requirements/'
STATEMENT = 'I have read and understood the site safety briefing.'


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class CustomRequirementTests(TestCase):
    def setUp(self):
        cache.clear()
        self.manager = make_user('cr-manager@test.com', role=make_role('cr_manager', permission_codenames=['attendance_requirement.manage', 'attendance_requirement.view']))
        self.viewer = make_user('cr-viewer@test.com', role=make_role('cr_viewer', permission_codenames=['attendance_requirement.view']))
        self.waiver = make_user('cr-waiver@test.com', role=make_role('cr_waiver', permission_codenames=['attendance_requirement.waive', 'attendance_requirement.view']))
        self.admin = make_user('cr-admin@test.com', role=make_role('cr_admin', permission_codenames=['settings.edit', 'settings.view']))
        self.worker = make_user('cr-worker@test.com', role=make_role('cr_worker', permission_codenames=[]), designation='Technician')
        self.other = make_user('cr-other@test.com', role=make_role('cr_other', permission_codenames=[]), designation='Clerk')

    def _create(self, user=None, **extra):
        body = {'label': 'Safety briefing', 'statement': STATEMENT, 'scope': {}, **extra}
        return _client(user or self.manager).post(BASE + 'custom/', body, format='json')

    # ── permissions ──
    def test_manage_permission_creates_and_it_starts_off(self):
        response = self._create()
        self.assertEqual(response.status_code, 201)
        row = AttendanceCustomRequirement.objects.get(key=response.data['data']['key'])
        self.assertTrue(row.key.startswith('custom_'))
        self.assertEqual(AttendanceRequirement.objects.get(key=row.key).mode, 'off')
        self.assertTrue(AuditLog.objects.filter(action='attendance_requirement_created').exists())

    def test_settings_edit_holders_can_create_too(self):
        self.assertEqual(self._create(self.admin).status_code, 201)

    def test_view_and_waive_permissions_cannot_create_and_employees_cannot_see_the_settings(self):
        self.assertEqual(self._create(self.viewer).status_code, 403)
        self.assertEqual(self._create(self.waiver).status_code, 403)
        self.assertEqual(_client(self.worker).get(BASE + 'settings/').status_code, 403)
        self.assertEqual(_client(self.viewer).get(BASE + 'settings/').status_code, 200)

    def test_only_waive_permission_can_waive(self):
        key = self._create().data['data']['key']
        body = {'employeeId': str(self.worker.pk), 'key': key, 'reason': 'On a site visit',
                'expiresOn': (timezone.localdate() + datetime.timedelta(days=5)).isoformat()}
        self.assertEqual(_client(self.manager).post(BASE + 'waivers/', body, format='json').status_code, 403)
        self.assertEqual(_client(self.waiver).post(BASE + 'waivers/', body, format='json').status_code, 201)

    # ── validation ──
    def test_name_and_statement_are_required_and_sized(self):
        self.assertEqual(self._create(label='ab').status_code, 400)
        self.assertEqual(self._create(statement='too short').status_code, 400)

    def test_scope_must_name_real_branches(self):
        self.assertEqual(self._create(scope={'branches': ['999999']}).status_code, 400)
        self.assertEqual(self._create(scope='everyone').status_code, 400)

    # ── who it applies to ──
    def test_everyone_by_default_and_narrowed_by_designation(self):
        key = self._create().data['data']['key']
        AttendanceRequirement.objects.filter(key=key).update(mode='warn')
        mine = lambda user: [i for i in requirements.my_checklist(user)['items'] if i['key'] == key]  # noqa: E731
        self.assertEqual(len(mine(self.worker)), 1)
        self.assertEqual(len(mine(self.other)), 1)
        item_id = AttendanceCustomRequirement.objects.get(key=key).pk
        _client(self.manager).patch(f'{BASE}custom/{item_id}/', {'label': 'Safety briefing', 'statement': STATEMENT, 'scope': {'designations': ['Technician']}}, format='json')
        self.assertEqual(len(mine(self.worker)), 1)
        self.assertEqual(mine(self.other), [])

    def test_narrowed_by_branch(self):
        branch = _branch('CRB1', 'Crane Bay')
        self.worker.branch_fk = branch
        self.worker.save(update_fields=['branch_fk'])
        key = self._create(scope={'branches': [str(branch.pk)]}).data['data']['key']
        AttendanceRequirement.objects.filter(key=key).update(mode='warn')
        self.assertEqual(len([i for i in requirements.my_checklist(self.worker)['items'] if i['key'] == key]), 1)
        self.assertEqual([i for i in requirements.my_checklist(self.other)['items'] if i['key'] == key], [])

    # ── the employee's confirmation ──
    def test_employee_confirms_and_the_checklist_shows_it_met(self):
        key = self._create().data['data']['key']
        AttendanceRequirement.objects.filter(key=key).update(mode='warn')
        item = [i for i in requirements.my_checklist(self.worker)['items'] if i['key'] == key][0]
        self.assertEqual((item['isMet'], item['isConfirmable'], item['statement']), (False, True, STATEMENT))
        self.assertEqual(_client(self.worker).post(f'{BASE}{key}/confirm/').status_code, 200)
        self.assertEqual(_client(self.worker).post(f'{BASE}{key}/confirm/').status_code, 200)   # again: nothing changes
        self.assertEqual(AttendanceRequirementConfirmation.objects.filter(employee=self.worker).count(), 1)
        item = [i for i in requirements.my_checklist(self.worker)['items'] if i['key'] == key][0]
        self.assertTrue(item['isMet'])

    def test_cannot_confirm_a_built_in_or_unknown_requirement_or_one_that_is_not_yours(self):
        self.assertEqual(_client(self.worker).post(f'{BASE}profile_photo/confirm/').status_code, 400)
        self.assertEqual(_client(self.worker).post(f'{BASE}custom_nope/confirm/').status_code, 400)
        key = self._create(scope={'designations': ['Technician']}).data['data']['key']
        self.assertEqual(_client(self.other).post(f'{BASE}{key}/confirm/').status_code, 400)

    def test_new_statement_clears_confirmations(self):
        key = self._create().data['data']['key']
        _client(self.worker).post(f'{BASE}{key}/confirm/')
        row = AttendanceCustomRequirement.objects.get(key=key)
        _client(self.manager).patch(f'{BASE}custom/{row.pk}/', {'label': row.label, 'statement': STATEMENT + ' Updated.', 'scope': {}}, format='json')
        self.assertFalse(AttendanceRequirementConfirmation.objects.exists())

    # ── it behaves like any requirement ──
    def test_block_mode_stops_clock_in_until_confirmed_or_waived(self):
        key = self._create().data['data']['key']
        AttendanceRequirement.objects.filter(key=key).update(mode='block', block_from=None)
        self.assertEqual(requirements.missing_blocking_keys(self.worker), [key])
        _client(self.worker).post(f'{BASE}{key}/confirm/')
        self.assertEqual(requirements.missing_blocking_keys(self.worker), [])

    def test_settings_lists_it_as_custom_with_its_statement_and_the_built_ins_are_not(self):
        key = self._create(scope={'designations': ['Clerk']}).data['data']['key']
        items = {i['key']: i for i in _client(self.admin).get(BASE + 'settings/').data['data']['items']}
        self.assertEqual((items[key]['isCustom'], items[key]['statement'], items[key]['scope']), (True, STATEMENT, {'designations': ['Clerk']}))
        self.assertFalse(items['profile_photo']['isCustom'])

    def test_archiving_switches_it_off_and_removes_it_from_checklists(self):
        key = self._create().data['data']['key']
        AttendanceRequirement.objects.filter(key=key).update(mode='block', block_from=None)
        row = AttendanceCustomRequirement.objects.get(key=key)
        self.assertEqual(_client(self.manager).delete(f'{BASE}custom/{row.pk}/').status_code, 200)
        self.assertEqual(AttendanceRequirement.objects.get(key=key).mode, 'off')
        self.assertEqual(requirements.missing_blocking_keys(self.worker), [])
        self.assertNotIn(key, [i['key'] for i in _client(self.admin).get(BASE + 'settings/').data['data']['items']])
        self.assertEqual(_client(self.manager).delete(f'{BASE}custom/{row.pk}/').status_code, 404)

    def test_options_list_what_can_narrow_it(self):
        _branch('CRB2', 'Dockside')
        data = _client(self.manager).get(BASE + 'custom/options/').data['data']
        self.assertIn('Dockside', [b['name'] for b in data['branches']])
        self.assertIn('Technician', data['designations'])
        self.assertEqual(_client(self.viewer).get(BASE + 'custom/options/').status_code, 200)

    # ── named employees ──
    def test_applies_to_chosen_employees_only(self):
        key = self._create(scope={'employees': [str(self.worker.pk)]}).data['data']['key']
        AttendanceRequirement.objects.filter(key=key).update(mode='warn')
        self.assertEqual(len([i for i in requirements.my_checklist(self.worker)['items'] if i['key'] == key]), 1)
        self.assertEqual([i for i in requirements.my_checklist(self.other)['items'] if i['key'] == key], [])
        shown = {i['key']: i for i in _client(self.admin).get(BASE + 'settings/').data['data']['items']}[key]
        self.assertEqual([p['name'] for p in shown['scopeEmployees']], [self.worker.full_name])

    def test_chosen_employees_must_exist(self):
        self.assertEqual(self._create(scope={'employees': ['not-an-id']}).status_code, 400)
        self.assertEqual(self._create(scope={'employees': ['11111111-1111-1111-1111-111111111111']}).status_code, 400)

    def test_employee_search_finds_by_name_code_and_is_limited_to_names(self):
        self.worker.full_name = 'Meera Nair'
        self.worker.save(update_fields=['full_name'])
        rows = _client(self.admin).get(BASE + 'custom/employees/?search=meera').data['data']
        self.assertEqual([row['name'] for row in rows], ['Meera Nair'])
        self.assertEqual(set(rows[0]), {'id', 'name', 'code'})
        self.assertEqual(_client(self.worker).get(BASE + 'custom/employees/').status_code, 403)
