"""Employee Directory with chosen columns (views_employee_directory): what is returned, to whom, and that nothing protected leaks."""
from __future__ import annotations

import datetime
import json
from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeProfile, User
from apps.payroll.models import EmployeeSalaryConfig

BRANCH = 'Directory Branch'
URL = '/api/employees/directory/'
FIELDS_URL = '/api/employees/directory/fields/'
EXPORT_URL = '/api/employees/export/'
VIEW = ['employees.view']
FULL = ['employees.view', 'employees.export', 'employees.view_sensitive', 'payroll.view', 'onboarding.edit']
PAN, ACCOUNT, AADHAAR = 'ABCDE1234F', '001234567890', '123412341234'
PROTECTED = ('pan_number', 'account_number', 'annual_ctc', 'date_of_birth', 'personal_email', 'esi_number', 'is_disabled', 'bank_name')


class DirectoryTestCase(TestCase):
    """People with synthetic data: an HR partner, someone with every permission, a manager, a plain viewer and three employees."""

    def setUp(self):
        cache.clear()
        self.viewer = self.person('dir_view', 'DR-V', permissions=VIEW)
        self.hr = self.person('dir_hr', 'DR-HR', permissions=['employees.view', 'employees.export', 'onboarding.edit'])
        self.full = self.person('dir_full', 'DR-FULL', permissions=FULL)
        self.manager = make_user(
            'dir_mgr@example.com', role=make_role('dir_mgr', permission_codenames=VIEW, can_manage_team=True), employee_id='DR-M', branch=BRANCH,
            onboarding_status=User.ONBOARDING_COMPLETE, full_name='Meera Nair')
        self.asha = self.person('asha.rao', 'DR-1', full_name='Asha Rao', phone='+919000000001', employee_type='Permanent', reporting_manager=self.manager,
                                date_of_joining=datetime.date(2024, 4, 1))
        self.bala = self.person('bala.k', 'DR-2', full_name='Bala Krishna', employee_type='Contract', date_of_joining=datetime.date(2025, 6, 15))
        self.chitra = self.person('chitra', 'DR-3', full_name='Chitra Devi', employee_type='', phone='', onboarding_status=User.ONBOARDING_PENDING)
        self.far = self.person('dir_far', 'DR-9', branch='Elsewhere')
        self.profile(self.asha, gender='female', date_of_birth=datetime.date(1994, 7, 13), pan_number=PAN, account_number=ACCOUNT,
                     aadhaar_number=AADHAAR, personal_email='asha.home@example.com', bank_name='Test Bank', total_experience_years=Decimal('3.5'),
                     year_of_passing=2015, is_disabled=True, esi_number='1234567890')
        self.profile(self.bala, gender='male', date_of_birth=datetime.date(1990, 1, 2), year_of_passing=2011)

    def person(self, name, code, permissions=(), branch=BRANCH, **extra) -> User:
        extra.setdefault('onboarding_status', User.ONBOARDING_COMPLETE)
        role = make_role(name, permission_codenames=list(permissions)) if permissions else None
        return make_user(f'{name}@example.com', role=role, employee_id=code, branch=branch, **extra)

    def profile(self, user, **values):
        EmployeeProfile.objects.update_or_create(user=user, defaults=values)

    def api(self, user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def ask(self, user, expected=200, **body):
        response = self.api(user).post(URL, {'columns': [], **body}, format='json')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data['data'] if expected == 200 else response.data

    def codes(self, user=None, **body) -> list[str]:
        return [row['employee_id'] for row in self.ask(user or self.full, page_size=50, **body)['results']]

    def filtered(self, field, op, value=None, user=None) -> set[str]:
        return set(self.codes(user, filters=[{'field': field, 'op': op, 'value': value}]))


class DirectoryColumnTests(DirectoryTestCase):
    def test_the_official_email_of_every_listed_employee(self):
        rows = self.ask(self.viewer, columns=['work_email'], page_size=50)['results']
        self.assertEqual({row['employee_id']: row['values'] for row in rows}['DR-1'], {'work_email': 'asha.rao@example.com'})
        self.assertTrue(all(row['values']['work_email'] for row in rows))

    def test_values_have_plain_json_types_and_numbers_are_masked(self):
        EmployeeSalaryConfig.objects.create(employee=self.asha, annual_ctc=Decimal('480000'), effective_from=datetime.date(2026, 1, 1))
        columns = ['date_of_birth', 'gender', 'annual_ctc', 'monthly_ctc', 'pan_number', 'account_number', 'aadhaar_number', 'is_disabled', 'phone']
        data = self.ask(self.full, columns=columns, toolbar={'search': 'DR-1'})
        self.assertEqual(data['results'][0]['values'], {
            'date_of_birth': '1994-07-13', 'gender': 'Female', 'annual_ctc': '480000.00', 'monthly_ctc': '40000.00', 'pan_number': '••••234F',
            'account_number': '••••7890', 'aadhaar_number': '••••1234', 'is_disabled': True, 'phone': '+919000000001',
        })
        self.assertNotIn(PAN, json.dumps(data))
        self.assertNotIn(ACCOUNT, json.dumps(data))

    def test_every_field_can_be_shown_sorted_and_filtered(self):
        catalogue = self.api(self.full).get(FIELDS_URL).data['data']
        fields = [item for group in catalogue['categories'] for item in group['fields']]
        self.assertGreater(len(fields), 125)
        for start in range(0, len(fields), 50):
            self.ask(self.full, columns=[item['key'] for item in fields[start:start + 50]])
        samples = {'text': 'a', 'date': '2020-01-01', 'number': '1'}
        for item in fields:
            self.assertTrue(item['operators'], item['key'])
            for op in item['operators']:
                value = [item['options'][0]['value']] if item['kind'] == 'choice' and item['options'] else samples.get(item['kind'], ['x'])
                value = [value, value] if op == 'between' else value
                self.ask(self.full, filters=[{'field': item['key'], 'op': op, 'value': value}])
            if item['is_sortable']:
                self.assertEqual(len(self.codes(sort={'field': item['key'], 'direction': 'desc'})), 7, item['key'])
            else:
                self.ask(self.full, expected=400, sort={'field': item['key']})

    def test_paging_and_the_number_of_queries(self):
        page = self.ask(self.full, page=2, page_size=3)
        self.assertEqual((page['count'], page['page'], page['total_pages'], len(page['results'])), (7, 2, 3, 3))
        self.ask(self.full, expected=400, page_size=51)
        columns = ['family_members', 'all_institutions', 'primary_skills', 'annual_ctc', 'missing_documents', 'department', 'reporting_manager']
        few = self._queries(columns)
        for number in range(8):
            self.person(f'dir_more{number}', f'DR-X{number}')
        self.assertLessEqual(self._queries(columns), few + 3)

    def _queries(self, columns) -> int:
        with CaptureQueriesContext(connection) as queries:
            self.ask(self.full, columns=columns, page_size=50)
        return len(queries)


class DirectoryAccessTests(DirectoryTestCase):
    def test_no_login_and_no_permission(self):
        for method, url in (('post', URL), ('get', FIELDS_URL), ('get', '/api/employees/directory/views/'), ('post', '/api/employees/directory/views/')):
            self.assertEqual(getattr(APIClient(), method)(url, {}, format='json').status_code, 401, url)
            self.assertEqual(getattr(self.api(self.asha), method)(url, {}, format='json').status_code, 403, url)

    def test_each_person_sees_only_their_own_scope(self):
        self.assertNotIn('DR-9', self.codes())
        self.assertEqual(self.codes(self.manager), ['DR-1'])
        self.assertEqual(self.codes(self.person('dir_lost', 'DR-L', permissions=FULL, branch='')), [])
        self.assertEqual(self.codes(self.manager, toolbar={'branch': 'Elsewhere'}), [])

    def test_a_protected_field_is_refused_as_column_filter_and_sort(self):
        for user in (self.viewer, self.manager):
            for key in PROTECTED:
                refusals = [
                    self.ask(user, expected=400, columns=[key]),
                    self.ask(user, expected=400, filters=[{'field': key, 'op': 'is_not_empty'}]),
                    self.ask(user, expected=400, sort={'field': key}),
                ]
                # Said exactly as for a field that does not exist, so nothing is learned by asking.
                unknown = self.ask(user, expected=400, columns=['no_such_field'])
                self.assertTrue(all(refusal['message'] == unknown['message'] for refusal in refusals), key)

    def test_hr_sees_personal_details_but_not_id_numbers_or_pay(self):
        self.ask(self.hr, columns=['date_of_birth', 'personal_email', 'bank_name'])
        for key in ('pan_number', 'account_number', 'annual_ctc', 'esi_number', 'is_disabled'):
            self.ask(self.hr, expected=400, columns=[key])

    def test_the_catalogue_does_not_even_name_a_protected_field(self):
        named = json.dumps(self.api(self.viewer).get(FIELDS_URL).data['data'])
        for key in PROTECTED:
            self.assertNotIn(f'"{key}"', named)
        self.assertIn('"work_email"', named)

    def test_the_rows_carry_nothing_beyond_the_chosen_columns(self):
        row = self.ask(self.manager, columns=['work_email'])['results'][0]
        self.assertNotIn('profile', row)
        self.assertNotIn('documents', row)
        for secret in ('1994-07-13', 'asha.home@example.com', 'Test Bank', '1234567890'):
            self.assertNotIn(secret, json.dumps(row))

    def test_the_dropdown_values_come_from_the_viewers_own_scope(self):
        def locations(user):
            groups = self.api(user).get(FIELDS_URL).data['data']['categories']
            return [option['value'] for group in groups for item in group['fields'] if item['key'] == 'branch' for option in item['options']]
        self.assertEqual(locations(self.viewer), [BRANCH])

    def test_the_plain_list_no_longer_returns_protected_details(self):
        def details(user):
            rows = self.api(user).get('/api/employees/?search=DR-1').data['data']['results']
            return rows[0]['profile']
        self.assertEqual(details(self.manager), {})
        hr = details(self.hr)
        self.assertEqual(hr['date_of_birth'], '1994-07-13')
        self.assertNotIn('esi_number', hr)
        self.assertNotIn('is_disabled', hr)
        self.assertEqual(details(self.full)['esi_number'], '1234567890')

    def test_the_plain_list_and_the_cards_show_nobody_to_someone_without_a_scope(self):
        lost = self.person('dir_lost', 'DR-L', permissions=VIEW, branch='')
        self.assertEqual(self.api(lost).get('/api/employees/').data['data']['count'], 0)
        self.assertEqual(self.api(lost).get('/api/employees/stats/').data['data']['total'], 0)


class DirectoryExportTests(DirectoryTestCase):
    def export(self, user, expected=200, **body):
        response = self.api(user).post(EXPORT_URL, body, format='json')
        self.assertEqual(response.status_code, expected, getattr(response, 'data', None))
        return response

    def sheet(self, response) -> list[list]:
        import io

        from openpyxl import load_workbook
        return [[cell.value for cell in row] for row in load_workbook(io.BytesIO(response.content)).active.iter_rows()]

    def test_exactly_the_chosen_columns_in_order_and_every_filtered_employee(self):
        body = {'filters': [{'field': 'employee_type', 'op': 'is_not', 'value': ['Contract']}, {'field': 'full_name', 'op': 'contains', 'value': 'a'}],
                'sort': {'field': 'full_name', 'direction': 'desc'}, 'toolbar': {'search': 'DR-'}}
        rows = self.sheet(self.export(self.hr, fields=['employee_id', 'work_email', 'full_name'], **body))
        self.assertEqual(rows[0], ['Employee ID', 'Official Email', 'Full Name'])
        self.assertEqual([row[0] for row in rows[1:]], self.codes(self.hr, **body))
        self.assertIn('DR-3', [row[0] for row in rows[1:]])       # still onboarding, but the table lists them

    def test_a_protected_field_cannot_be_exported_or_used_to_filter_an_export(self):
        self.export(self.hr, 403, fields=['employee_id', 'pan_number'])
        self.export(self.hr, 400, fields=['employee_id'], filters=[{'field': 'pan_number', 'op': 'is_not_empty'}])
        self.export(self.hr, 400, fields=['employee_id'], sort={'field': 'annual_ctc'})
        self.export(self.viewer, 403, fields=['employee_id'])
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())

    def test_the_log_names_the_protected_fields_and_filters_but_no_values(self):
        self.export(self.full, fields=['employee_id', 'pan_number'], toolbar={'search': 'asha'},
                    filters=[{'field': 'personal_email', 'op': 'contains', 'value': 'asha.home'}])
        changes = AuditLog.objects.get(action='employees_exported').changes
        self.assertEqual((changes['rows'], changes['protected_fields'], changes['filters']), (1, ['pan_number'], {'search': '<given>'}))
        self.assertEqual(changes['added_filters'], [{'field': 'personal_email', 'op': 'contains'}])
        self.assertNotIn('asha', json.dumps(changes))
        self.assertNotIn(PAN, json.dumps(changes))

    def test_the_count_follows_the_same_filters(self):
        body = {'filters': [{'field': 'employee_type', 'op': 'is', 'value': ['Contract']}]}
        self.assertEqual(self.api(self.hr).post(f'{EXPORT_URL}fields/', body, format='json').data['data']['employee_count'], 1)
