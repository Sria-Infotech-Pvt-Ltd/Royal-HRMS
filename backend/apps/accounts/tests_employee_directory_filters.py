"""Employee Directory: every filter operator, sorting, and what is refused (services_directory_filters)."""
from __future__ import annotations

import datetime

from django.utils import timezone

from apps.accounts.models import (
    DocumentTypeConfig, EducationRecord, EmployeeDocument, EmployeeSkill, OnboardingFieldConfig, OrgUnit, Placement, Position, User,
)
from apps.accounts.tests_employee_directory import DirectoryTestCase
from apps.hrms.models import SEP_APPROVED, LeavePolicy, SeparationRequest

EVERYONE = {'DR-V', 'DR-HR', 'DR-FULL', 'DR-M', 'DR-1', 'DR-2', 'DR-3'}


class DirectoryFilterTests(DirectoryTestCase):
    def test_text(self):
        self.assertEqual(self.filtered('full_name', 'contains', 'ASHA'), {'DR-1'})
        self.assertEqual(self.filtered('full_name', 'equals', 'asha rao'), {'DR-1'})
        self.assertEqual(self.filtered('full_name', 'not_contains', 'asha'), EVERYONE - {'DR-1'})
        self.assertEqual(self.filtered('full_name', 'contains', '%'), set())       # a wildcard is just a character

    def test_empty_and_not_empty_split_everyone(self):
        for key, given in (('phone', {'DR-1'}), ('personal_email', {'DR-1'}), ('pan_number', {'DR-1'}), ('account_number', {'DR-1'})):
            self.assertEqual(self.filtered(key, 'is_not_empty') & {'DR-1', 'DR-3'}, given, key)
            self.assertEqual(self.filtered(key, 'is_empty') | self.filtered(key, 'is_not_empty'), EVERYONE, key)
            self.assertFalse(self.filtered(key, 'is_empty') & self.filtered(key, 'is_not_empty'), key)

    def test_nobody_is_without_an_official_email(self):
        self.assertEqual(self.filtered('work_email', 'is_empty'), set())
        self.assertEqual(self.filtered('work_email', 'not_contains', '@example.com'), set())

    def test_dropdown_with_several_values_and_not_set(self):
        self.assertEqual(self.filtered('gender', 'is', ['female', 'male']), {'DR-1', 'DR-2'})
        self.assertEqual(self.filtered('gender', 'is_not', ['female']), EVERYONE - {'DR-1'})       # includes people with none recorded
        self.assertEqual(self.filtered('gender', 'is', ['']), EVERYONE - {'DR-1', 'DR-2'})
        self.assertIn('DR-3', self.filtered('employee_type', 'is', ['']))
        self.assertEqual(self.filtered('is_disabled', 'is', ['yes']), {'DR-1'})

    def test_dates_and_numbers(self):
        self.assertEqual(self.filtered('date_of_birth', 'on', '1994-07-13'), {'DR-1'})
        self.assertEqual(self.filtered('date_of_birth', 'before', '1994-07-13'), {'DR-2'})
        self.assertEqual(self.filtered('date_of_joining', 'after', '2025-06-14') & {'DR-1', 'DR-2'}, {'DR-2'})
        self.assertEqual(self.filtered('date_of_birth', 'between', ['1990-01-02', '1994-07-13']), {'DR-1', 'DR-2'})
        self.assertEqual(self.filtered('year_of_passing', 'greater_than', '2011'), {'DR-1'})
        self.assertEqual(self.filtered('year_of_passing', 'between', [2011, 2015]), {'DR-1', 'DR-2'})
        self.assertEqual(self.filtered('year_of_passing', 'less_than', '999999999'), {'DR-1', 'DR-2'})
        self.assertEqual(self.filtered('total_experience_years', 'equals', '3.5'), {'DR-1'})

    def test_filters_are_combined_with_and_together_with_the_toolbar(self):
        filters = [{'field': 'gender', 'op': 'is', 'value': ['female', 'male']}, {'field': 'year_of_passing', 'op': 'less_than', 'value': 2015}]
        self.assertEqual(self.codes(filters=filters), ['DR-2'])
        self.assertEqual(self.codes(filters=filters, toolbar={'employee_type': 'Permanent'}), [])

    def test_values_worked_out_from_the_seat_match_what_the_table_shows(self):
        parent = OrgUnit.objects.create(name='Dir Division')
        unit = OrgUnit.objects.create(name='Dir Web Team', parent=parent)
        chief = Position.objects.create(org_unit=parent, title='Dir Chief', grade='L5', is_chief=True)
        Placement.objects.create(position=chief, employee=self.chitra, effective_from=datetime.date(2020, 1, 1))
        seat = Position.objects.create(org_unit=unit, title='Dir Developer', grade='L2')
        Placement.objects.create(position=seat, employee=self.bala, effective_from=datetime.date(2024, 1, 1))
        self.assertEqual(self.filtered('department', 'is', ['Dir Web Team']), {'DR-2'})
        self.assertEqual(self.filtered('parent_department', 'is', ['Dir Division']), {'DR-2'})
        self.assertEqual(self.filtered('grade', 'is', ['L2']), {'DR-2'})
        self.assertEqual(self.filtered('reporting_manager', 'equals', 'Meera Nair'), set())     # picked by hand, not in the org chart
        self.assertIn('DR-2', self.filtered('reporting_manager', 'equals', 'Chitra Devi'))      # from the org chart
        self._assert_same_as_shown('reporting_manager', 'reporting_manager_id', 'department', 'grade')

    def test_status_and_stage_match_what_the_table_shows(self):
        today = timezone.localdate()
        User.objects.filter(pk=self.bala.pk).update(login_disabled=True)
        User.objects.filter(pk=self.viewer.pk).update(account_activated_at=None)
        User.objects.filter(pk=self.hr.pk).update(date_of_joining=today + datetime.timedelta(days=9), account_activated_at=timezone.now())
        SeparationRequest.objects.create(
            employee=self.asha, status=SEP_APPROVED, request_date=today, proposed_last_working_day=today + datetime.timedelta(days=5))
        User.objects.filter(pk=self.asha.pk).update(account_activated_at=timezone.now(), activation_pending=False)
        self.assertEqual(self.filtered('status', 'is', ['disabled']), {'DR-2'})
        self.assertEqual(self.filtered('status', 'is', ['notice_period']), {'DR-1'})
        self.assertEqual(self.filtered('on_notice', 'is', ['yes']), {'DR-1'})
        self.assertEqual(self.filtered('last_working_day', 'after', today.isoformat()), {'DR-1'})
        self.assertIn('DR-HR', self.filtered('employment_stage', 'is', ['pre_joining']))
        self._assert_same_as_shown('status', 'employment_stage', 'account_status', 'onboarding_status')

    def _assert_same_as_shown(self, *keys):
        """Filtering by each shown value returns exactly the people showing it."""
        catalogue = self.api(self.full).get('/api/employees/directory/fields/').data['data']['categories']
        fields = {item['key']: item for group in catalogue for item in group['fields']}
        rows = self.ask(self.full, columns=list(keys), page_size=50)['results']
        for key in keys:
            for shown in {row['values'][key] for row in rows if row['values'][key]}:
                value = shown
                if fields[key]['kind'] == 'choice':
                    value = [option['value'] for option in fields[key]['options'] if option['label'] == shown]
                expected = {row['employee_id'] for row in rows if row['values'][key] == shown}
                self.assertEqual(self.filtered(key, 'is' if fields[key]['kind'] == 'choice' else 'equals', value), expected, (key, shown))

    def test_related_records_documents_and_company_fields(self):
        for institution in ('JNTU', 'Osmania'):
            EducationRecord.objects.create(employee=self.asha, level='bachelors', institution=institution)
        EmployeeSkill.objects.create(employee=self.asha, skill_text='Python', is_primary=True)
        EmployeeSkill.objects.create(employee=self.bala, skill_text='Python', is_primary=False)
        DocumentTypeConfig.objects.all().delete()
        DocumentTypeConfig.objects.create(type_key='dir_pan', label='PAN scan', visible=True, required=True)
        EmployeeDocument.objects.create(user=self.asha, document_type='dir_pan', file='x/pan.pdf', file_name='pan.pdf', file_size=1)
        OnboardingFieldConfig.objects.create(field_key='dir_tshirt', label='T-shirt Size', step=0, is_custom=True)
        self.profile(self.bala, custom_field_values={'dir_tshirt': 'XL'})
        self.assertEqual(self.filtered('all_institutions', 'contains', 'osm'), {'DR-1'})
        self.assertEqual(self.filtered('all_institutions', 'not_contains', 'osm'), EVERYONE - {'DR-1'})
        self.assertEqual(self.filtered('all_institutions', 'is_empty'), EVERYONE - {'DR-1'})
        self.assertEqual(self.filtered('primary_skills', 'equals', 'python'), {'DR-1'})
        self.assertEqual(self.filtered('document:dir_pan', 'is', ['not_uploaded']), EVERYONE - {'DR-1'})
        self.assertEqual(self.filtered('document:dir_pan', 'is', ['pending']), {'DR-1'})
        self.assertEqual(self.filtered('missing_documents', 'is_not_empty'), EVERYONE - {'DR-1'})
        self.assertEqual(self.filtered('custom:dir_tshirt', 'equals', 'xl'), {'DR-2'})

    def test_a_leave_plan_is_named_by_its_label_or_its_leave_type(self):
        named = LeavePolicy.objects.create(leave_type='dir_festival', leave_type_label='Festival Leave')
        plain, _ = LeavePolicy.objects.get_or_create(leave_type='casual', defaults={'leave_type_label': ''})
        LeavePolicy.objects.filter(pk=plain.pk).update(leave_type_label='')
        User.objects.filter(pk=self.asha.pk).update(leave_plan=named)
        User.objects.filter(pk=self.bala.pk).update(leave_plan=plain)
        self.assertEqual(self.filtered('leave_plan', 'is', ['Festival Leave']), {'DR-1'})
        self._assert_same_as_shown('leave_plan')

    def test_sorting_puts_missing_values_last_and_keeps_id_order_for_ties(self):
        self.assertEqual(self.codes(sort={'field': 'date_of_birth', 'direction': 'asc'})[:2], ['DR-2', 'DR-1'])
        self.assertEqual(self.codes(sort={'field': 'date_of_birth', 'direction': 'desc'})[:2], ['DR-1', 'DR-2'])
        names = [code for code in self.codes(sort={'field': 'full_name', 'direction': 'desc'}) if code in {'DR-1', 'DR-2', 'DR-3'}]
        self.assertEqual(names, ['DR-3', 'DR-2', 'DR-1'])
        self.assertEqual(self.codes(), self.codes(sort={'field': 'employee_id', 'direction': 'asc'}))
        self.assertEqual(self.codes(sort={'field': 'employee_id', 'direction': 'desc'})[-1], self.codes()[0])


class DirectoryRefusalTests(DirectoryTestCase):
    def test_unknown_operators_values_and_shapes_are_refused(self):
        bad = [
            {'field': 'full_name', 'op': 'regex', 'value': 'a'}, {'field': 'full_name', 'op': 'is', 'value': ['a']},
            {'field': 'full_name', 'op': 'contains', 'value': ''}, {'field': 'full_name', 'op': 'contains', 'value': 'a' * 201},
            {'field': 'full_name', 'op': 'contains', 'value': 'a\x00'}, {'field': 'full_name', 'op': 'contains', 'value': {'a': 1}},
            {'field': 'gender', 'op': 'is', 'value': ['robot']}, {'field': 'gender', 'op': 'is', 'value': []}, {'field': 'gender', 'op': 'is', 'value': 'male'},
            {'field': 'date_of_birth', 'op': 'on', 'value': '13/07/1994'}, {'field': 'date_of_birth', 'op': 'between', 'value': ['1994-01-01']},
            {'field': 'date_of_birth', 'op': 'between', 'value': ['1994-01-02', '1994-01-01']}, {'field': 'year_of_passing', 'op': 'equals', 'value': 'NaN'},
            {'field': 'year_of_passing', 'op': 'equals', 'value': '2015.5'}, {'field': 'year_of_passing', 'op': 'equals', 'value': True},
            {'field': 'pan_number', 'op': 'contains', 'value': 'ABC'}, {'field': 'pan_number', 'op': 'equals', 'value': 'ABCDE1234F'},
            {'field': 'password', 'op': 'is_not_empty'}, {'field': 'user__password', 'op': 'contains', 'value': 'a'}, {'field': None, 'op': 'contains'},
            {'field': ['full_name'], 'op': 'contains', 'value': 'a'}, {}, 'full_name',
        ]
        for entry in bad:
            self.ask(self.full, expected=400, filters=[entry])
        self.ask(self.full, expected=400, filters='all')
        self.ask(self.full, expected=400, filters=[{'field': 'full_name', 'op': 'contains', 'value': 'a'}] * 21)

    def test_columns_sort_and_toolbar_are_checked(self):
        for columns in (None, 'full_name', ['password'], [None], [{}], [['full_name']], ['full_name'] * 61):
            self.ask(self.full, expected=400, columns=columns)
        for sort in ('full_name', {'field': 'pan_number'}, {'field': 'full_name', 'direction': 'sideways'}, {'field': 'password'}):
            self.ask(self.full, expected=400, sort=sort)
        for toolbar in ('x', {'own_separation_request': 'x'}, {'search': 5}, {'status': 'wrong'}):
            self.ask(self.full, expected=400, toolbar=toolbar)

    def test_sql_in_a_value_is_only_text(self):
        self.assertEqual(self.filtered('full_name', 'contains', "'; DROP TABLE hrms_users; --"), set())
        self.assertEqual(self.filtered('department', 'is', ["x') OR 1=1 --"]), set())
        self.assertEqual(len(self.codes()), 7)
