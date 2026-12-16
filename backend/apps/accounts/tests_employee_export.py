"""Employee Data Excel export (POST /api/employees/export/).

Covers permissions per role, branch/manager/tenant scope (same rules as the
Employees list), selected / filtered / all exports, column selection,
Alternative Email, sensitive-field restriction and masking, formula-injection
protection, leading zeros, the 5,000-row limit and the audit log entry.
"""
from __future__ import annotations

import io
from datetime import date
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.employee_export import (
    DEFAULT_FIELD_KEYS, FIELDS, mask_identifier, safe_text,
)
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeProfile
from apps.accounts.tests import _login

DEFAULT_HEADERS = [
    'Employee ID', 'Employee Name', 'Primary Email', 'Mobile Number', 'Date of Joining',
    'Branch', 'Department', 'Designation', 'Reporting Manager', 'Employee Status',
]
KW = {'onboarding_status': 'complete'}


def _rows(resp):
    wb = load_workbook(io.BytesIO(resp.content))
    ws = wb.active
    return [[c.value for c in row] for row in ws.iter_rows()], ws


class ExportBase(TestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse('employee-export')
        # Company-wide admin: settings.edit grants every-branch access.
        hr_role = make_role('exp_company_admin', permission_codenames=[
            'settings.edit', 'employees.view', 'employees.edit', 'employees.export'])
        # Production HR Admin after migration 0077: no settings.edit, so its
        # scope is its branch — or, with no branch, the list's fallback.
        hr_like_role = make_role('exp_hr_like', permission_codenames=[
            'employees.view', 'employees.edit', 'employees.export'])
        sys_role = make_role('exp_sys_admin', permission_codenames=['settings.edit', 'employees.view'])
        ba_role = make_role('exp_branch_admin', permission_codenames=[
            'settings.edit', 'employees.view', 'employees.edit', 'employees.export'])
        ba_role.can_manage_branch = True
        ba_role.save()
        self.mgr_role = make_role('exp_manager', permission_codenames=['employees.view', 'employees.export'],
                                  can_manage_team=True)
        mgr_noexp_role = make_role('exp_manager_noexp', permission_codenames=['employees.view'],
                                   can_manage_team=True)
        branch_hr_role = make_role('exp_branch_hr', permission_codenames=['employees.view', 'employees.export'])
        view_only_role = make_role('exp_view_only', permission_codenames=['employees.view'])
        export_only_role = make_role('exp_export_only', permission_codenames=['employees.export'])
        emp_role = make_role('exp_employee', permission_codenames=['attendance.view'])

        self.hr = make_user('hr.exp@test.com', role=hr_role, branch='', employee_id='HR001',
                            full_name='Hr Admin', **KW)
        self.sys = make_user('sys.exp@test.com', role=sys_role, branch='Alpha', employee_id='SY001', **KW)
        self.ba = make_user('ba.exp@test.com', role=ba_role, branch='Alpha', employee_id='BA001', **KW)
        self.ba_blank = make_user('bab.exp@test.com', role=ba_role, branch='', employee_id='BA002', **KW)
        self.mgr = make_user('mgr.exp@test.com', role=self.mgr_role, branch='Alpha', employee_id='MG001',
                             full_name='Manager One', **KW)
        self.mgr_noexp = make_user('mgr2.exp@test.com', role=mgr_noexp_role, branch='Alpha',
                                   employee_id='MG002', **KW)
        self.branch_hr = make_user('bhr.exp@test.com', role=branch_hr_role, branch='Beta',
                                   employee_id='BH001', **KW)
        self.nobranch_hr = make_user('nbhr.exp@test.com', role=branch_hr_role, branch='',
                                     employee_id='BH002', **KW)
        self.view_only = make_user('vo.exp@test.com', role=view_only_role, branch='Alpha',
                                   employee_id='VO001', **KW)
        self.export_only = make_user('eo.exp@test.com', role=export_only_role, branch='Alpha',
                                     employee_id='EO001', **KW)
        self.hr_like_branch = make_user('hrl.exp@test.com', role=hr_like_role, branch='Beta',
                                        employee_id='HL001', **KW)
        self.hr_like_nobranch = make_user('hrl2.exp@test.com', role=hr_like_role, branch='',
                                          employee_id='HL002', **KW)
        self.superuser = make_user('su.exp@test.com', role=None, employee_id='SU001', is_superuser=True,
                                   is_staff=True, **KW)

        self.e1 = make_user('e1.exp@test.com', role=emp_role, branch='Alpha', department='Ops',
                            designation='Analyst', employee_id='00123', full_name='Asha Alpha',
                            phone='0987654321', date_of_joining=date(2024, 1, 15), must_change_password=False,
                            reporting_manager=self.mgr, **KW)
        self.e2 = make_user('e2.exp@test.com', role=emp_role, branch='Alpha', department='Sales',
                            employee_id='E0002', full_name='Bala Alpha', reporting_manager=self.mgr, **KW)
        self.e3 = make_user('e3.exp@test.com', role=emp_role, branch='Beta', department='Ops',
                            employee_id='E0003', full_name='Chitra Beta', **KW)
        self.e_inactive = make_user('e4.exp@test.com', role=emp_role, branch='Beta', department='Ops',
                                    employee_id='E0004', full_name='Dev Beta', is_active=False, **KW)
        self.candidate = make_user('cand.exp@test.com', role=None, branch='Alpha', employee_id='',
                                   full_name='Portal Candidate', **KW)
        EmployeeProfile.objects.create(
            user=self.e1, alternate_email='asha.personal@test.com', date_of_birth=date(1990, 5, 6),
            pan_number='ABCDE1234F', uan_number='100200300400', esi_number='1234567890',
            account_number='001122334455', ifsc_code='HDFC0001234', bank_name='HDFC Bank',
            name_as_per_aadhar='Asha Alpha', current_address='1 Main Road',
        )

    def client_for(self, user):
        c = APIClient()
        _login(c, user.email)
        return c

    def export(self, user, **body):
        body.setdefault('scope', 'all')
        body.setdefault('fields', list(DEFAULT_FIELD_KEYS))
        return self.client_for(user).post(self.url, body, format='json')

    def exported_ids(self, resp):
        self.assertEqual(resp.status_code, 200, getattr(resp, 'data', None))
        rows, _ = _rows(resp)
        return {r[0] for r in rows[1:]}


ALL_STAFF = {'HR001', 'SY001', 'BA001', 'BA002', 'MG001', 'MG002', 'BH001', 'BH002', 'VO001', 'EO001',
             'HL001', 'HL002', 'SU001', '00123', 'E0002', 'E0003', 'E0004'}


class PermissionTests(ExportBase):
    def test_employee_without_employee_permissions_is_refused(self):
        emp = make_user('plain.exp@test.com', role=self.e1.role, branch='Alpha', employee_id='PL001', **KW)
        c = self.client_for(emp)
        self.assertEqual(c.get(self.url).status_code, 403)
        resp = c.post(self.url, {'scope': 'all', 'fields': ['employee_id']}, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_view_without_export_and_export_without_view_are_refused(self):
        for user in (self.view_only, self.export_only, self.mgr_noexp):
            self.assertEqual(self.export(user).status_code, 403, user.email)
            self.assertEqual(self.client_for(user).get(self.url).status_code, 403, user.email)
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())

    def test_unauthenticated_is_refused(self):
        resp = APIClient().post(self.url, {'scope': 'all', 'fields': ['employee_id']}, format='json')
        self.assertIn(resp.status_code, (401, 403))

    def test_catalogue_lists_groups_and_marks_sensitive_fields(self):
        resp = self.client_for(self.branch_hr).get(self.url)
        self.assertEqual(resp.status_code, 200)
        data = resp.data['data']
        self.assertEqual(data['max_rows'], 5000)
        self.assertFalse(data['can_view_sensitive'])
        labels = [g['label'] for g in data['groups']]
        self.assertEqual(labels[:8], [
            'Basic Information', 'Contact Information', 'Employment Details', 'Personal Information',
            'Education and Previous Experience', 'Emergency Contact', 'Statutory Details', 'Bank Details'])
        fields = {f['key']: f for g in data['groups'] for f in g['fields']}
        self.assertFalse(fields['pan_number']['allowed'])
        self.assertTrue(fields['alternate_email']['allowed'])
        self.assertFalse(fields['alternate_email']['default'])
        self.assertTrue(self.client_for(self.hr).get(self.url).data['data']['can_view_sensitive'])

    def test_catalogue_has_no_salary_aadhaar_number_or_document_fields(self):
        keys = {f.key for f in FIELDS}
        for forbidden in ('salary', 'ctc', 'aadhaar_number', 'aadhar_number', 'documents', 'photo'):
            self.assertFalse(any(forbidden in k for k in keys), forbidden)


class ScopeTests(ExportBase):
    def test_company_wide_hr_admin_system_admin_and_superuser_export_everyone(self):
        for user in (self.hr, self.sys, self.superuser):
            self.assertEqual(self.exported_ids(self.export(user)), ALL_STAFF, user.email)

    def test_branch_admin_exports_only_own_branch(self):
        ids = self.exported_ids(self.export(self.ba))
        self.assertEqual(ids, {'SY001', 'BA001', 'MG001', 'MG002', 'VO001', 'EO001', '00123', 'E0002'})

    def test_branch_admin_without_branch_gets_no_records(self):
        resp = self.export(self.ba_blank)
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())

    def test_manager_with_export_gets_only_direct_reports(self):
        self.assertEqual(self.exported_ids(self.export(self.mgr)), {'00123', 'E0002'})

    def test_branch_scoped_user_gets_own_branch(self):
        self.assertEqual(self.exported_ids(self.export(self.branch_hr)),
                         {'BH001', 'HL001', 'E0003', 'E0004'})

    def test_hr_admin_without_settings_edit_is_branch_scoped(self):
        # Production HR Admin (0077 removed settings.edit): own branch only.
        self.assertEqual(self.exported_ids(self.export(self.hr_like_branch)),
                         {'BH001', 'HL001', 'E0003', 'E0004'})

    def test_hr_admin_without_branch_or_view_all_cannot_export(self):
        resp = self.export(self.hr_like_nobranch)
        self.assertEqual(resp.status_code, 403)

    def test_user_without_company_wide_access_or_branch_is_refused(self):
        resp = self.export(self.nobranch_hr)
        self.assertEqual(resp.status_code, 403)
        self.assertIn('not assigned to a branch', resp.data['message'])

    def test_list_and_details_follow_the_same_rule(self):
        # No branch and no employees.view_all: the list is empty and details
        # are not found, exactly like the export.
        c = self.client_for(self.nobranch_hr)
        resp = c.get(reverse('employee-list-create'), {'page_size': 50})
        self.assertEqual((resp.status_code, resp.data['data']['count']), (200, 0))
        self.assertEqual(c.get(reverse('employee-detail', args=['00123'])).status_code, 404)

    def test_branchless_user_with_view_all_exports_everyone(self):
        role = make_role('exp_hr_view_all', permission_codenames=[
            'employees.view', 'employees.export', 'employees.view_all'])
        user = make_user('hrva.exp@test.com', role=role, branch='', employee_id='HV001', **KW)
        self.assertEqual(self.exported_ids(self.export(user)), ALL_STAFF | {'HV001'})

    def test_view_all_does_not_widen_a_user_with_a_branch(self):
        role = make_role('exp_hr_view_all_branch', permission_codenames=[
            'employees.view', 'employees.export', 'employees.view_all'])
        user = make_user('hrvab.exp@test.com', role=role, branch='Beta', employee_id='HV002', **KW)
        self.assertEqual(self.exported_ids(self.export(user)),
                         {'BH001', 'HL001', 'HV002', 'E0003', 'E0004'})

    def test_portal_candidates_without_employee_id_are_never_exported(self):
        rows, _ = _rows(self.export(self.hr))
        self.assertNotIn('Portal Candidate', [r[1] for r in rows])


class SelectedAndFilteredTests(ExportBase):
    def test_selected_exports_only_selected_and_drops_out_of_scope_ids(self):
        resp = self.export(self.ba, scope='selected', employee_ids=['00123', 'E0003', 'NOPE'])
        self.assertEqual(self.exported_ids(resp), {'00123'})       # E0003 is in another branch
        log = AuditLog.objects.get(action='employees_exported')
        self.assertEqual((log.changes['requested_count'], log.changes['row_count']), (3, 1))

    def test_selected_outside_scope_only_returns_clear_error(self):
        resp = self.export(self.mgr, scope='selected', employee_ids=['E0003'])
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['message'], 'None of the selected employees are available for export.')

    def test_empty_or_missing_selection_never_exports_everyone(self):
        for ids in ([], None, '00123', [''], [1]):
            body = {'scope': 'selected', 'fields': ['employee_id']}
            if ids is not None:
                body['employee_ids'] = ids
            resp = self.client_for(self.hr).post(self.url, body, format='json')
            self.assertEqual(resp.status_code, 400, ids)
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())

    def test_ids_or_filters_with_the_wrong_scope_are_rejected(self):
        self.assertEqual(self.export(self.hr, scope='all', employee_ids=['00123']).status_code, 400)
        self.assertEqual(self.export(self.hr, scope='all', filters={'branch': 'Alpha'}).status_code, 400)
        self.assertEqual(self.export(self.hr, scope='selected', employee_ids=['00123'],
                                     filters={'branch': 'Alpha'}).status_code, 400)

    def test_filtered_applies_list_filters_across_all_pages(self):
        emp_role = self.e1.role
        for i in range(55):
            make_user(f'bulk{i}.exp@test.com', role=emp_role, branch='Gamma', department='Bulk',
                      employee_id=f'G{i:04d}', **KW)
        resp = self.export(self.hr, scope='filtered', filters={'branch': 'Gamma', 'department': 'Bulk'})
        self.assertEqual(len(self.exported_ids(resp)), 55)        # the list API caps a page at 50

    def test_filtered_status_and_search(self):
        self.assertEqual(self.exported_ids(self.export(
            self.hr, scope='filtered', filters={'status': 'inactive'})), {'E0004'})
        resp = self.export(self.hr, scope='filtered', filters={'search': 'Chitra', 'branch': 'Beta'})
        self.assertEqual(self.exported_ids(resp), {'E0003'})
        changes = AuditLog.objects.filter(action='employees_exported').latest('created_at').changes
        self.assertEqual(changes['filters'], {'branch': 'Beta', 'search_applied': True})
        self.assertNotIn('Chitra', str(changes))                  # the search text is not stored

    def test_filters_cannot_widen_branch_scope(self):
        resp = self.export(self.ba, scope='filtered', filters={'branch': 'Beta'})
        self.assertEqual(resp.status_code, 400)                    # Beta is outside a Alpha Branch Admin's scope

    def test_invalid_parameters_are_rejected(self):
        for body in (
            {'scope': 'everything', 'fields': ['employee_id']},
            {'scope': 'filtered', 'fields': ['employee_id'], 'filters': {'salary': '1'}},
            {'scope': 'filtered', 'fields': ['employee_id'], 'filters': {'status': 'gone'}},
            {'scope': 'filtered', 'fields': ['employee_id'], 'filters': {'branch': ['Alpha']}},
            {'scope': 'filtered', 'fields': ['employee_id'], 'filters': 'Alpha'},
            {'scope': 'all', 'fields': ['employee_id'], 'page': 2},
        ):
            resp = self.client_for(self.hr).post(self.url, body, format='json')
            self.assertEqual(resp.status_code, 400, body)


class ColumnTests(ExportBase):
    def test_default_columns_and_values(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123'])
        rows, ws = _rows(resp)
        self.assertEqual(rows[0], DEFAULT_HEADERS)
        row = rows[1]
        self.assertEqual(row[0], '00123')                          # leading zeros kept
        self.assertEqual(row[1], 'Asha Alpha')
        self.assertEqual(row[3], '0987654321')
        self.assertEqual(row[4].date(), date(2024, 1, 15))
        self.assertEqual(row[8], 'Manager One')
        self.assertEqual(row[9], 'Active')
        self.assertEqual(ws['A2'].data_type, 's')
        self.assertEqual(resp['Content-Type'],
                         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertIn('attachment; filename="employees_export_', resp['Content-Disposition'])

    def test_alternative_email_is_an_optional_column(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123', 'E0002'],
                           fields=['employee_id', 'alternate_email'])
        rows, _ = _rows(resp)
        self.assertEqual(rows[0], ['Employee ID', 'Alternative Email'])
        self.assertEqual(dict((r[0], r[1]) for r in rows[1:]),
                         {'00123': 'asha.personal@test.com', 'E0002': None})

    def test_columns_follow_catalogue_order_and_duplicates_collapse(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123'],
                           fields=['branch', 'employee_id', 'branch'])
        self.assertEqual(_rows(resp)[0][0], ['Employee ID', 'Branch'])

    def test_unknown_or_empty_fields_are_rejected(self):
        self.assertEqual(self.export(self.hr, fields=['employee_id', 'salary']).status_code, 400)
        self.assertEqual(self.export(self.hr, fields=[]).status_code, 400)
        self.assertEqual(self.export(self.hr, fields='employee_id').status_code, 400)
        self.assertEqual(self.export(self.hr, fields=[{'k': 1}]).status_code, 400)


class SensitiveFieldTests(ExportBase):
    SENSITIVE = ['date_of_birth', 'current_address', 'pan_number', 'uan_number', 'esi_number',
                 'account_number', 'ifsc_code', 'bank_name', 'name_as_per_aadhar']

    def test_sensitive_fields_are_not_default(self):
        self.assertFalse(set(self.SENSITIVE) & set(DEFAULT_FIELD_KEYS))

    def test_direct_api_request_without_employees_edit_is_refused(self):
        for user in (self.branch_hr, self.mgr):
            for key in self.SENSITIVE:
                resp = self.export(user, fields=['employee_id', key])
                self.assertEqual(resp.status_code, 403, (user.email, key))
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())

    def test_identifiers_are_always_masked(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123'], fields=[
            'employee_id', 'date_of_birth', 'pan_number', 'uan_number', 'esi_number',
            'account_number', 'ifsc_code', 'bank_name'])
        rows, _ = _rows(resp)
        self.assertEqual(rows[0], ['Employee ID', 'Date of Birth', 'PAN (Masked)', 'UAN (Masked)',
                                   'ESI Number (Masked)', 'Bank Name', 'Account Number (Masked)', 'IFSC Code'])
        _, dob, pan, uan, esi, bank, acct, ifsc = rows[1]
        self.assertEqual(dob.date(), date(1990, 5, 6))
        self.assertEqual((pan, uan, esi, acct), ('XXXXXX234F', 'XXXXXXXX0400', 'XXXXXX7890', 'XXXXXXXX4455'))
        self.assertEqual((bank, ifsc), ('HDFC Bank', 'HDFC0001234'))
        body = resp.content
        for raw in (b'ABCDE1234F', b'100200300400', b'001122334455'):
            self.assertNotIn(raw, body)

    def test_mask_helper(self):
        self.assertEqual(mask_identifier(''), '')
        self.assertEqual(mask_identifier(None), '')
        self.assertEqual(mask_identifier('123'), 'XXX')
        self.assertEqual(mask_identifier(' ABCDE1234F '), 'XXXXXX234F')


class FormulaInjectionTests(ExportBase):
    def test_formula_values_are_neutralised_and_stored_as_text(self):
        self.e2.full_name = '=HYPERLINK("http://evil.test","x")'
        self.e2.designation = '@SUM(A1)'
        self.e2.phone = '+91 98765 43210'
        self.e2.save()
        resp = self.export(self.hr, scope='selected', employee_ids=['E0002'],
                           fields=['employee_id', 'full_name', 'phone', 'designation'])
        rows, ws = _rows(resp)
        self.assertEqual(rows[1], ['E0002', '\'=HYPERLINK("http://evil.test","x")', '+91 98765 43210',
                                   "'@SUM(A1)"])
        for col in 'ABCD':
            self.assertEqual(ws[f'{col}2'].data_type, 's')

    def test_safe_text_helper(self):
        for raw, expected in (('=1+1', "'=1+1"), ('-2+3', "'-2+3"), ('\tx', "'\tx"), ('@x', "'@x"),
                              ('+91 98765', '+91 98765'), ('-', '-'), ('plain', 'plain'), (None, '')):
            self.assertEqual(safe_text(raw), expected, raw)


class LimitAuditAndQueryTests(ExportBase):
    def test_over_the_limit_is_refused_without_truncation(self):
        with mock.patch('apps.accounts.employee_export.MAX_EXPORT_ROWS', 3):
            resp = self.export(self.hr)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('more than the limit of 3', resp.data['message'])
        self.assertIn('narrow the filters', resp.data['message'])
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())

    def test_selection_larger_than_the_limit_is_refused(self):
        with mock.patch('apps.accounts.employee_export.MAX_EXPORT_ROWS', 2):
            resp = self.export(self.hr, scope='selected', employee_ids=['00123', 'E0002', 'E0003'])
        self.assertEqual(resp.status_code, 400)

    def test_successful_export_is_audited_without_personal_data(self):
        self.export(self.ba, scope='filtered', filters={'department': 'Ops'},
                    fields=['employee_id', 'full_name', 'email', 'alternate_email'])
        log = AuditLog.objects.get(action='employees_exported')
        self.assertEqual(log.user, self.ba)
        self.assertEqual(log.module, 'employees')
        self.assertEqual(log.branch, 'Alpha')
        self.assertEqual(log.changes, {
            'scope': 'filtered', 'fields': ['employee_id', 'full_name', 'email', 'alternate_email'],
            'filters': {'department': 'Ops'}, 'requested_count': None, 'row_count': 1, 'format': 'xlsx'})
        self.assertNotIn('asha', str(log.changes).lower())

    def test_failed_exports_are_not_audited(self):
        self.export(self.hr, fields=['nope'])
        self.export(self.view_only)
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())

    def test_query_count_does_not_grow_with_rows(self):
        fields = [f.key for f in FIELDS]

        def count(ids):
            c = self.client_for(self.hr)
            with CaptureQueriesContext(connection) as ctx:
                resp = c.post(self.url, {'scope': 'selected', 'employee_ids': ids, 'fields': fields},
                              format='json')
            self.assertEqual(resp.status_code, 200)
            return len(ctx.captured_queries)

        count(['00123'])                                     # warm-up: one-time per-process caches
        self.assertEqual(count(['00123']), count(['00123', 'E0002', 'E0003', 'E0004', 'MG001']))


class TenantIsolationTests(ExportBase):
    OTHER_CODE = 'EXPISO'
    OTHER_SCHEMA = 'tenant_expiso_test'

    @classmethod
    def setUpClass(cls):
        from django_tenants.utils import get_public_schema_name, schema_context
        from apps.tenants.models import ALL_MODULES, Client as ClientModel
        with schema_context(get_public_schema_name()):
            stale = ClientModel.objects.filter(company_code=cls.OTHER_CODE).first()
            if stale:                       # left over from an interrupted --keepdb run
                stale.delete(force_drop=True)
            cls.other = ClientModel(schema_name=cls.OTHER_SCHEMA, company_code=cls.OTHER_CODE,
                                    company_name='Export Isolation Co', enabled_modules=list(ALL_MODULES),
                                    is_active=True)
            cls.other.save()
        try:
            with cls.other:
                make_user('other.exp@test.com', role=None, employee_id='OTHER1', branch='Alpha',
                          full_name='Other Company Person', **KW)
            super().setUpClass()
        except Exception:
            cls._drop_other()
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            super().tearDownClass()
        finally:
            cls._drop_other()

    @classmethod
    def _drop_other(cls):
        from django_tenants.utils import get_public_schema_name, schema_context
        with schema_context(get_public_schema_name()):
            cls.other.delete(force_drop=True)

    def test_other_companys_employees_are_never_exported(self):
        ids = self.exported_ids(self.export(self.hr))
        self.assertNotIn('OTHER1', ids)
        resp = self.export(self.hr, scope='selected', employee_ids=['OTHER1'])
        self.assertEqual(resp.status_code, 400)


class CustomFieldTests(ExportBase):
    def setUp(self):
        super().setUp()
        from apps.accounts.models import OnboardingFieldConfig as C
        C.objects.create(field_key='exp_tshirt', label='T-Shirt Size', field_type=C.TYPE_DROPDOWN,
                         options=['S', 'M'], allow_multiple=True, step=C.STEP_PERSONAL, is_custom=True)
        C.objects.create(field_key='exp_vegan', label='Vegetarian', field_type=C.TYPE_CHECKBOX,
                         step=C.STEP_PERSONAL, is_custom=True, order=1)
        C.objects.create(field_key='exp_code', label='Locker Code', field_type=C.TYPE_TEXT,
                         step=C.STEP_PERSONAL, is_custom=True, order=2)
        C.objects.create(field_key='exp_photo', label='Badge Photo', field_type=C.TYPE_FILE,
                         step=C.STEP_PERSONAL, is_custom=True, order=3)
        self.e1.profile.custom_field_values = {
            'exp_tshirt': ['S', 'M'], 'exp_vegan': True, 'exp_code': '=cmd|calc', 'exp_photo': 'x.png'}
        self.e1.profile.save()

    def test_catalogue_offers_custom_fields_but_never_file_fields(self):
        groups = self.client_for(self.hr).get(self.url).data['data']['groups']
        custom = next(g for g in groups if g['key'] == 'custom')
        self.assertEqual(custom['label'], 'Custom Onboarding Fields')
        keys = [f['key'] for f in custom['fields']]
        self.assertIn('custom__exp_tshirt', keys)
        self.assertNotIn('custom__exp_photo', keys)
        self.assertTrue(all(f['allowed'] and not f['default'] for f in custom['fields']))

    def test_custom_values_are_exported_and_formula_safe(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123', 'E0002'], fields=[
            'employee_id', 'custom__exp_tshirt', 'custom__exp_vegan', 'custom__exp_code'])
        rows, _ = _rows(resp)
        self.assertEqual(rows[0], ['Employee ID', 'T-Shirt Size', 'Vegetarian', 'Locker Code'])
        by_id = {r[0]: r[1:] for r in rows[1:]}
        self.assertEqual(by_id['00123'], ['S, M', 'Yes', "'=cmd|calc"])
        self.assertEqual(by_id['E0002'], [None, None, None])

    def test_file_and_unknown_custom_keys_are_rejected(self):
        for key in ('custom__exp_photo', 'custom__nope'):
            self.assertEqual(self.export(self.hr, fields=['employee_id', key]).status_code, 400, key)

    def test_branch_users_can_export_custom_fields(self):
        resp = self.export(self.ba, scope='selected', employee_ids=['00123'],
                           fields=['employee_id', 'custom__exp_code'])
        self.assertEqual(resp.status_code, 200)


class ExperienceSheetTests(ExportBase):
    def setUp(self):
        super().setUp()
        p = self.e1.profile
        p.previous_employer, p.previous_designation, p.leaving_reason = 'Acme Ltd', 'Analyst', 'Growth'
        p.highest_qualification = 'MBA'
        p.save()                          # the profile signal creates experience record 1

    def test_experience_goes_to_its_own_sheet_linked_by_employee_id(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123', 'E0002'], fields=[
            'employee_id', 'highest_qualification', 'previous_employer', 'leaving_reason'])
        wb = load_workbook(io.BytesIO(resp.content))
        self.assertEqual(wb.sheetnames, ['Employees', 'Previous Experience'])
        main = [[c.value for c in r] for r in wb['Employees'].iter_rows()]
        self.assertEqual(main[0], ['Employee ID', 'Highest Qualification'])
        exp = [[c.value for c in r] for r in wb['Previous Experience'].iter_rows()]
        self.assertEqual(exp, [
            ['Employee ID', 'Employee Name', 'Record No.', 'Previous Employer', 'Reason for Leaving'],
            ['00123', 'Asha Alpha', 1, 'Acme Ltd', 'Growth'],          # E0002 has no experience -> no row
        ])

    def test_multiple_records_with_dates_are_all_written(self):
        from apps.accounts.experience import replace_records
        replace_records(self.e1, [
            {'employer': 'A Co', 'designation': 'Dev', 'from_date': date(2018, 1, 1),
             'to_date': date(2020, 6, 30), 'leaving_reason': ''},
            {'employer': 'B Co', 'designation': 'Lead', 'from_date': None, 'to_date': None,
             'leaving_reason': 'Move'},
        ])
        resp = self.export(self.hr, scope='selected', employee_ids=['00123'], fields=[
            'employee_id', 'previous_employer', 'previous_designation', 'experience_from', 'experience_to'])
        exp = [[c.value for c in r] for r in load_workbook(io.BytesIO(resp.content))['Previous Experience'].iter_rows()]
        self.assertEqual(exp[0], ['Employee ID', 'Employee Name', 'Record No.', 'Previous Employer',
                                  'Previous Designation', 'Experience From', 'Experience To'])
        self.assertEqual(exp[1][:5], ['00123', 'Asha Alpha', 1, 'A Co', 'Dev'])
        self.assertEqual((exp[1][5].date(), exp[1][6].date()), (date(2018, 1, 1), date(2020, 6, 30)))
        self.assertEqual(exp[2], ['00123', 'Asha Alpha', 2, 'B Co', 'Lead', None, None])

    def test_experience_query_count_does_not_grow_with_rows(self):
        from apps.accounts.experience import replace_records
        for emp in (self.e2, self.e3):
            replace_records(emp, [{'employer': 'X', 'designation': '', 'from_date': None, 'to_date': None,
                                   'leaving_reason': ''}] * 2)

        def count(ids):
            c = self.client_for(self.hr)
            with CaptureQueriesContext(connection) as ctx:
                resp = c.post(self.url, {'scope': 'selected', 'employee_ids': ids,
                                         'fields': ['employee_id', 'previous_employer']}, format='json')
            self.assertEqual(resp.status_code, 200)
            return len(ctx.captured_queries)

        count(['00123'])
        self.assertEqual(count(['00123']), count(['00123', 'E0002', 'E0003']))

    def test_only_experience_fields_still_gives_a_linked_employees_sheet(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123'], fields=['previous_employer'])
        wb = load_workbook(io.BytesIO(resp.content))
        self.assertEqual([c.value for c in next(wb['Employees'].iter_rows())], ['Employee ID', 'Employee Name'])

    def test_no_experience_field_no_experience_sheet(self):
        resp = self.export(self.hr, scope='selected', employee_ids=['00123'])
        self.assertEqual(load_workbook(io.BytesIO(resp.content)).sheetnames, ['Employees'])


class RateLimitTests(ExportBase):
    def test_exports_are_rate_limited_per_user(self):
        from apps.accounts.throttles import EmployeeExportRateThrottle
        with mock.patch.object(EmployeeExportRateThrottle, 'rate', '2/hour'):
            c = self.client_for(self.hr)
            body = {'scope': 'selected', 'employee_ids': ['00123'], 'fields': ['employee_id']}
            self.assertEqual(c.post(self.url, body, format='json').status_code, 200)
            self.assertEqual(c.post(self.url, body, format='json').status_code, 200)
            self.assertEqual(c.post(self.url, body, format='json').status_code, 429)
            self.assertEqual(c.get(self.url).status_code, 200)               # catalogue is not limited
            other = self.client_for(self.ba)                                  # separate bucket per user
            self.assertEqual(other.post(self.url, body, format='json').status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action='employees_exported', user=self.hr).count(), 2)

    def test_default_rate_is_twenty_per_hour(self):
        from apps.accounts.throttles import EmployeeExportRateThrottle
        self.assertEqual(EmployeeExportRateThrottle.rate, '20/hour')
