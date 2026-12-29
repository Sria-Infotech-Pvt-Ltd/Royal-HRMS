"""Employee Directory > Export Excel (views_employee_export): who is exported, which fields, permissions, cell safety, audit."""
from __future__ import annotations

import datetime
import io
from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import (
    AuditLog, DocumentTypeConfig, EducationRecord, EmployeeDocument, EmployeeProfile, OnboardingFieldConfig, User,
)
from apps.accounts.services_lifecycle_status import ONBOARDING_STAGE_LABELS
from apps.payroll.models import EmployeeSalaryConfig

BRANCH = 'Export Branch'
URL = '/api/employees/export/'
FIELDS_URL = '/api/employees/export/fields/'
BASE = ['employees.view', 'employees.export']


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class EmployeeExportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.hr = self._person('xp_hr', 'XP-HR', permissions=[*BASE, 'onboarding.edit'])
        self.full = self._person('xp_full', 'XP-FULL', permissions=[*BASE, 'employees.view_sensitive', 'payroll.view', 'onboarding.edit'])
        self.asha = self._person('xp_asha', 'XP-1', phone='+919000000001')
        self.submitted = self._person('xp_sub', 'XP-2', onboarding=User.ONBOARDING_SUBMITTED)
        self._person('xp_pending', 'XP-3', onboarding=User.ONBOARDING_PENDING)
        self._person('xp_far', 'XP-4', branch='Elsewhere')
        EmployeeProfile.objects.update_or_create(user=self.asha, defaults={
            'gender': 'female', 'date_of_birth': datetime.date(1994, 7, 13), 'pan_number': 'ABCDE1234F',
            'account_number': '001234567890',
            'father_name': '=HYPERLINK("http://x")', 'custom_field_values': {'tshirt': 'M'},
        })

    def _person(self, name, code, permissions=(), branch=BRANCH, onboarding=User.ONBOARDING_COMPLETE, **extra):
        user = make_user(f'{name}@example.com', role=make_role(name, permission_codenames=list(permissions)), employee_id=code, branch=branch, **extra)
        User.objects.filter(pk=user.pk).update(onboarding_status=onboarding)
        user.refresh_from_db()
        return user

    def _sheet(self, fields, user=None, query=''):
        response = _api(user or self.hr).post(f'{URL}{query}', {'fields': fields}, format='json')
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        sheet = load_workbook(io.BytesIO(response.content)).active
        header, *rows = list(sheet.iter_rows())
        labels = [cell.value for cell in header]
        people = [dict(zip(labels, row)) for row in rows]
        return labels, {person['Employee ID'].value: person for person in people}

    def test_one_row_per_listed_employee_in_scope_and_the_columns_in_the_order_asked(self):
        header, rows = self._sheet(['date_of_birth', 'employee_id', 'gender', 'onboarding_status'])
        self.assertEqual(header, ['Date of Birth', 'Employee ID', 'Gender', 'Onboarding Status'])
        self.assertEqual(set(rows), {'XP-HR', 'XP-FULL', 'XP-1', 'XP-2', 'XP-3'})      # everyone the directory lists, onboarded or not
        self.assertEqual(rows['XP-1']['Date of Birth'].value.date(), datetime.date(1994, 7, 13))
        self.assertEqual(rows['XP-1']['Gender'].value, 'Female')
        self.assertEqual(rows['XP-2']['Onboarding Status'].value, ONBOARDING_STAGE_LABELS['awaiting_review'])

    def test_the_directory_filters_apply_and_nobody_left_is_an_error(self):
        _, rows = self._sheet(['employee_id'], query='?search=XP-1')
        self.assertEqual(set(rows), {'XP-1'})
        response = _api(self.hr).post(f'{URL}?search=nobody-here', {'fields': ['employee_id']}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(_api(self.hr).post(f'{URL}?status=wrong', {'fields': ['employee_id']}, format='json').status_code, 400)

    def test_the_catalogue_locks_what_the_viewer_may_not_export_and_counts_employees(self):
        data = _api(self.hr).get(FIELDS_URL).data['data']
        self.assertEqual(data['employee_count'], 5)
        self.assertEqual(len(data['categories']), 11)
        locked = {item['key'] for category in data['categories'] for item in category['fields'] if item['is_locked']}
        self.assertLessEqual({'pan_number', 'aadhaar_number', 'account_number', 'annual_ctc'}, locked)
        self.assertNotIn('full_name', locked)
        full = _api(self.full).get(FIELDS_URL).data['data']
        self.assertFalse(any(item['is_locked'] for category in full['categories'] for item in category['fields']))
        keys = [item['key'] for category in full['categories'] for item in category['fields']]
        self.assertEqual(len(keys), len(set(keys)))

    def test_locked_fields_are_refused_and_allowed_ones_keep_every_digit(self):
        for key in ('pan_number', 'annual_ctc'):
            self.assertEqual(_api(self.hr).post(URL, {'fields': ['employee_id', key]}, format='json').status_code, 403)
        self.assertFalse(AuditLog.objects.filter(action='employees_exported', user=self.hr).exists())
        EmployeeSalaryConfig.objects.create(employee=self.asha, annual_ctc=Decimal('480000'), effective_from=datetime.date(2026, 1, 1))
        _, rows = self._sheet(['employee_id', 'pan_number', 'account_number', 'annual_ctc', 'monthly_ctc'], user=self.full)
        self.assertEqual(
            [cell.value for cell in rows['XP-1'].values()], ['XP-1', 'ABCDE1234F', '001234567890', 480000, 40000])

    def test_personal_and_record_fields_need_the_permission_that_opens_them(self):
        payroll = self._person('xp_pay', 'XP-PAY', permissions=[*BASE, 'employees.view_sensitive', 'payroll.view'])
        for key in ('family_members', 'family_dates_of_birth', 'nominees', 'all_institutions', 'all_employers', 'highest_qualification', 'date_of_birth'):
            self.assertEqual(_api(payroll).post(URL, {'fields': ['employee_id', key]}, format='json').status_code, 403, key)
        self._sheet(['employee_id', 'work_email', 'pan_number', 'annual_ctc'], user=payroll)

    def test_text_typed_by_an_employee_is_never_a_formula(self):
        _, rows = self._sheet(['father_name', 'phone', 'employee_id'])
        father = rows['XP-1']["Father's Name"]
        self.assertEqual((father.data_type, father.value), ('s', '=HYPERLINK("http://x")'))
        self.assertEqual(rows['XP-1']['Mobile Number'].value, '+919000000001')

    def test_records_documents_and_company_fields(self):
        for level, institution in (('bachelors', 'JNTU'), ('hsc', '')):
            EducationRecord.objects.create(employee=self.asha, level=level, institution=institution)
        DocumentTypeConfig.objects.update_or_create(type_key='pan_card', defaults={'label': 'PAN scan', 'visible': True})
        document = EmployeeDocument.objects.create(user=self.asha, document_type='pan_card', file='x/pan.pdf', file_name='pan.pdf', file_size=1)
        OnboardingFieldConfig.objects.create(field_key='tshirt', label='T-shirt Size', step=0, is_custom=True)
        _, rows = self._sheet(['custom:tshirt', 'employee_id', 'all_institutions', 'document:pan_card'], user=self.full)
        self.assertEqual(rows['XP-1']['T-shirt Size'].value, 'M')
        self.assertEqual(sorted(rows['XP-1']['All Institutions'].value.split(' | ')), ['-', 'JNTU'])
        uploaded = f'Uploaded ({document.get_verification_status_display()})'
        self.assertEqual(rows['XP-1']['PAN scan (Document)'].value, uploaded)
        self.assertEqual(rows['XP-2']['PAN scan (Document)'].value, 'Not uploaded')

    def test_choices_are_validated_and_permissions_required(self):
        for fields in ([], None, 'employee_id', [1], ['no_such_field']):
            self.assertEqual(_api(self.hr).post(URL, {'fields': fields}, format='json').status_code, 400, fields)
        for user in (self.asha, self._person('xp_view', 'XP-V', permissions=['employees.view'])):
            self.assertEqual(_api(user).post(URL, {'fields': ['employee_id']}, format='json').status_code, 403)
            self.assertEqual(_api(user).get(FIELDS_URL).status_code, 403)

    def test_someone_with_no_branch_exports_nobody(self):
        lost = self._person('xp_lost', 'XP-L', permissions=BASE, branch='')
        self.assertEqual(_api(lost).get(FIELDS_URL).data['data']['employee_count'], 0)

    def test_a_download_is_audited_with_its_fields(self):
        self._sheet(['employee_id', 'gender'], query='?search=XP-1')
        entry = AuditLog.objects.filter(action='employees_exported', user=self.hr).get()
        self.assertEqual((entry.changes['rows'], entry.changes['fields'], entry.changes['filters']), (1, ['employee_id', 'gender'], {'search': '<given>'}))
        self.assertEqual(entry.changes['employee_ids'], [str(self.asha.pk)])
        self._sheet(['employee_id', 'pan_number'], user=self.full, query='?search=XP-1')
        entry = AuditLog.objects.get(action='employees_exported', user=self.full)
        self.assertEqual(entry.changes['employee_ids'], [str(self.asha.pk)])

    def test_the_number_of_queries_does_not_grow_with_the_employees(self):
        fields = [item['key'] for category in _api(self.full).get(FIELDS_URL).data['data']['categories'] for item in category['fields']]
        few = self._query_count(fields)
        for number in range(8):
            self._person(f'xp_more{number}', f'XP-M{number}')
        self.assertLessEqual(self._query_count(fields), few + 8)

    def _query_count(self, fields) -> int:
        with CaptureQueriesContext(connection) as queries:
            self._sheet(fields, user=self.full)
        return len(queries)

    def test_the_directory_can_list_submitted_or_completed_onboarding(self):
        listed = _api(self.hr).get('/api/employees/', {'onboarding_stage': 'awaiting_review,completed'}).data['data']['results']
        self.assertEqual({row['employee_id'] for row in listed}, {'XP-HR', 'XP-FULL', 'XP-1', 'XP-2'})
        self.assertEqual(_api(self.hr).get('/api/employees/', {'onboarding_stage': 'completed,wrong'}).status_code, 400)
