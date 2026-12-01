"""Payroll setup (new engine), Phase 1: components, structures, assignments, payroll periods, tax slabs, settings."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll.models import PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_structure import PayStructure
from apps.payroll.models_tax_year import TaxRegime, TaxYearConfig
from apps.payroll.period_dates import remaining_sub_periods, sub_periods

API = '/api/payroll/setup'


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class _SetupBase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user('setup-admin@test.com', role=make_role('setup_admin', permission_codenames=['payroll.view', 'payroll.edit']))
        self.viewer = make_user('setup-viewer@test.com', role=make_role('setup_viewer', permission_codenames=['payroll.view']))
        self.outsider = make_user('setup-none@test.com', role=make_role('setup_none', permission_codenames=[]))
        self.employee = make_user('setup-emp@test.com', employee_id='SE001', full_name='Fictional Employee')
        self.api = _client(self.admin)

    def component(self, abbreviation, kind='earning', **extra):
        body = {'abbreviation': abbreviation, 'name': abbreviation.title(), 'type': kind, 'calculation_method': 'formula', **extra}
        response = self.api.post(f'{API}/components/', body, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['data']

    def submitted_structure(self, code='STD'):
        for abbreviation, kind, formula in (('BASIC', 'earning', 'base * 0.5'), ('HRA', 'earning', 'BASIC * 0.4'),
                                            ('PF', 'deduction', 'min(BASIC, 15000) * 0.12')):
            found = self.api.get(f'{API}/components/', {'q': abbreviation, 'page_size': 100}).json()['data']['results']
            if not any(row['abbreviation'] == abbreviation for row in found):
                self.component(abbreviation, kind, formula=formula)
        structure = self.api.post(f'{API}/structures/', {'code': code, 'name': 'Standard'}, format='json').json()['data']
        rows = [{'abbreviation': 'PF', 'sequence': 1}, {'abbreviation': 'BASIC', 'sequence': 1}, {'abbreviation': 'HRA', 'sequence': 2}]
        self.assertEqual(self.api.put(f'{API}/structures/{structure["id"]}/rows/', {'rows': rows}, format='json').status_code, 200)
        response = self.api.post(f'{API}/structures/{structure["id"]}/submit/')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']


class ComponentTests(_SetupBase):
    def test_create_and_read_back_with_spec_names(self):
        data = self.component('BASIC', formula='base * 0.5', depends_on_payment_days=True, is_statistical=False)
        self.assertEqual((data['abbreviation'], data['type'], data['amount_based_on_formula']), ('BASIC', 'earning', True))
        self.assertTrue(data['depends_on_payment_days'])
        self.assertTrue(AuditLog.objects.filter(action='salary_component_created', changes__code='BASIC').exists())

    def test_bad_abbreviation_reserved_name_duplicate_and_bad_formula_are_refused(self):
        self.component('HRA', formula='base * 0.2')
        for body, field in (({'abbreviation': '1BAD'}, 'abbreviation'), ({'abbreviation': 'BASE'}, 'abbreviation'),
                            ({'abbreviation': 'HRA'}, 'abbreviation'), ({'abbreviation': 'X1', 'formula': 'base *'}, 'formula')):
            response = self.api.post(f'{API}/components/', {'name': 'x', 'type': 'earning', 'calculation_method': 'formula',
                                                            'formula': 'base', **body}, format='json')
            self.assertEqual(response.status_code, 400, body)
            self.assertIn(field, response.json()['data'], body)

    def test_renaming_to_an_abbreviation_another_component_has_is_refused(self):
        self.component('DA', formula='base * 0.1')
        other = self.component('DA_X', formula='base * 0.2')
        response = self.api.patch(f'{API}/components/{other["id"]}/', {'abbreviation': 'DA'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('already uses this abbreviation', response.json()['message'])


class StructureTests(_SetupBase):
    def test_rows_are_checked_in_evaluation_order_and_a_forward_reference_blocks_submit(self):
        self.component('BASIC', formula='base * 0.5')
        self.component('HRA', formula='BASIC * 0.4')
        structure = self.api.post(f'{API}/structures/', {'code': 'BAD', 'name': 'Bad order'}, format='json').json()['data']
        response = self.api.put(f'{API}/structures/{structure["id"]}/rows/',
                                {'rows': [{'abbreviation': 'HRA', 'sequence': 1}, {'abbreviation': 'BASIC', 'sequence': 2}]}, format='json')
        self.assertTrue(any('calculated later' in problem for problem in response.json()['data']['problems']))
        submit = self.api.post(f'{API}/structures/{structure["id"]}/submit/')
        self.assertEqual(submit.status_code, 400)
        self.assertIn('calculated later', ' '.join(submit.json()['data']['problems']))

    def test_submitted_structure_is_locked_and_a_copy_is_the_next_draft_version(self):
        structure = self.submitted_structure()
        self.assertEqual(structure['status_label'], 'Submitted')
        self.assertEqual(self.api.patch(f'{API}/structures/{structure["id"]}/', {'name': 'x'}, format='json').status_code, 400)
        self.assertEqual(self.api.put(f'{API}/structures/{structure["id"]}/rows/', {'rows': []}, format='json').status_code, 400)
        copy = self.api.post(f'{API}/structures/{structure["id"]}/copy/').json()['data']
        self.assertEqual((copy['code'], copy['version'], copy['status'], len(copy['rows'])), ('STD-V2', 2, 'draft', 3))
        self.assertTrue(AuditLog.objects.filter(action='salary_structure_submitted').exists())

    def test_deductions_are_evaluated_after_earnings_whatever_their_sequence(self):
        structure = self.submitted_structure()   # PF (a deduction) has sequence 1 but reads BASIC: allowed, deductions go last
        self.assertEqual(structure['status'], 'published')

    def test_only_monthly_can_be_submitted_for_now(self):
        self.component('BASIC', formula='base')
        structure = self.api.post(f'{API}/structures/', {'code': 'WK', 'name': 'Weekly', 'payroll_frequency': 'weekly'}, format='json').json()['data']
        self.api.put(f'{API}/structures/{structure["id"]}/rows/', {'rows': [{'abbreviation': 'BASIC'}]}, format='json')
        response = self.api.post(f'{API}/structures/{structure["id"]}/submit/')
        self.assertIn('Only monthly', response.json()['message'])


class AssignmentTests(_SetupBase):
    def create(self, structure_id, from_date, base='30000'):
        body = {'employee': str(self.employee.pk), 'pay_structure': structure_id, 'from_date': from_date, 'base': base}
        response = self.api.post(f'{API}/assignments/', body, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['data']

    def test_history_is_kept_and_the_latest_submitted_one_on_or_before_the_date_applies(self):
        structure = self.submitted_structure()
        first = self.create(structure['id'], '2026-04-01')
        revised = self.create(structure['id'], '2026-10-01', base='36000')
        draft_only = self.create(structure['id'], '2026-11-01', base='99000')
        for assignment in (first, revised):
            self.assertEqual(self.api.post(f'{API}/assignments/{assignment["id"]}/submit/').status_code, 200)
        active = lambda day: self.api.get(f'{API}/assignments/active/', {'employee': 'SE001', 'date': day}).json()['data']['assignment']
        self.assertEqual(active('2026-06-15')['id'], first['id'])
        self.assertEqual(active('2026-11-15')['id'], revised['id'])   # the draft from 1 Nov does not count
        self.assertIsNone(active('2026-03-31'))
        self.assertEqual(draft_only['status'], 'draft')

    def test_rules_on_submit_and_change(self):
        draft_structure = self.api.post(f'{API}/structures/', {'code': 'DRAFTONLY', 'name': 'x'}, format='json').json()['data']
        assignment = self.create(draft_structure['id'], '2026-04-01')
        self.assertIn('submitted salary structure', self.api.post(f'{API}/assignments/{assignment["id"]}/submit/').json()['message'])
        structure = self.submitted_structure()
        one, two = self.create(structure['id'], '2026-04-01'), self.create(structure['id'], '2026-04-01')
        self.api.post(f'{API}/assignments/{one["id"]}/submit/')
        self.assertIn('already has a submitted assignment', self.api.post(f'{API}/assignments/{two["id"]}/submit/').json()['message'])
        self.assertEqual(self.api.patch(f'{API}/assignments/{one["id"]}/', {'base': '1'}, format='json').status_code, 400)
        blocked = self.api.post(f'{API}/structures/{structure["id"]}/cancel/')
        self.assertIn('submitted assignment(s) use this structure', blocked.json()['message'])
        self.assertEqual(self.api.post(f'{API}/assignments/{one["id"]}/cancel/').status_code, 200)
        self.assertEqual(self.api.post(f'{API}/structures/{structure["id"]}/cancel/').status_code, 200)

    def test_rows_made_by_the_existing_salary_flow_count_as_submitted(self):
        legacy = EmployeeCompensation.objects.create(employee=self.employee, annual_ctc=Decimal('600000'), effective_from=date(2026, 1, 1))
        self.assertEqual(legacy.status, EmployeeCompensation.STATUS_SUBMITTED)


class PeriodSlabSettingsTests(_SetupBase):
    def test_payroll_period_sub_periods_and_overlap(self):
        period = self.api.post(f'{API}/periods/', {'name': 'FY 2026-27', 'start_date': '2026-04-01', 'end_date': '2027-03-31'}, format='json')
        self.assertEqual(period.status_code, 201, period.content)
        self.assertEqual(len(period.json()['data']['sub_periods']), 12)
        overlap = self.api.post(f'{API}/periods/', {'name': 'x', 'start_date': '2027-01-01', 'end_date': '2027-06-30'}, format='json')
        self.assertEqual(overlap.status_code, 400)

    def test_tax_slab_rows_are_checked_and_stored_as_fractions_with_cess_in_step(self):
        TaxRegime.objects.get_or_create(code='new')
        body = {'name': 'New regime 2030', 'regime': 'new', 'financial_year_start': 2030, 'standard_exemption_amount': '75000',
                'other_charges': [{'name': 'Health and education cess', 'percent_of_tax': '4'}],
                'slab_rows': [{'from_amount': '0', 'to_amount': '400000', 'percent': '0'},
                              {'from_amount': '400000', 'to_amount': None, 'percent': '5'}]}
        response = self.api.post(f'{API}/tax-slabs/', body, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        stored = TaxYearConfig.objects.get(pk=response.json()['data']['id'])
        self.assertEqual(Decimal(stored.slabs[1]['rate']), Decimal('0.05'))
        self.assertEqual(stored.cess_rate, Decimal('0.04'))
        self.assertEqual(response.json()['data']['slabs'][1]['percent'], '5')
        gap = {**body, 'financial_year_start': 2031, 'slab_rows': [{'from_amount': '0', 'to_amount': '100', 'percent': '0'},
                                                                   {'from_amount': '200', 'to_amount': None, 'percent': '5'}]}
        self.assertIn('no gaps or overlaps', self.api.post(f'{API}/tax-slabs/', gap, format='json').json()['message'])

    def test_new_engine_settings_round_trip(self):
        PayrollSettings.objects.get_or_create()
        response = self.api.put('/api/payroll/settings/', {'payroll_based_on': 'leave', 'daily_wages_fraction_for_half_day': '0.5',
                                                           'net_pay_rounding': 'up'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(PayrollSettings.objects.first().payroll_based_on, 'leave')
        bad = self.api.put('/api/payroll/settings/', {'daily_wages_fraction_for_half_day': '1.5'}, format='json')
        self.assertEqual(bad.status_code, 400)


class PermissionTests(_SetupBase):
    def test_view_can_read_only_and_others_cannot_read(self):
        self.assertEqual(_client(self.viewer).get(f'{API}/components/').status_code, 200)
        self.assertEqual(_client(self.viewer).post(f'{API}/components/', {}, format='json').status_code, 403)
        self.assertEqual(_client(self.outsider).get(f'{API}/structures/').status_code, 403)
        check = _client(self.viewer).post(f'{API}/formula-check/', {'expression': 'BASIC * 2', 'known': ['BASIC']}, format='json')
        self.assertEqual((check.status_code, check.json()['data']['is_valid']), (200, True))
        unknown = _client(self.viewer).post(f'{API}/formula-check/', {'expression': 'DA * 2'}, format='json').json()['data']
        self.assertEqual(unknown['unknown_names'], ['DA'])


class PeriodDateTests(SimpleTestCase):
    def test_monthly_biweekly_and_remaining(self):
        months = sub_periods(date(2026, 4, 15), date(2026, 6, 10), 'monthly')
        self.assertEqual(months, [(date(2026, 4, 15), date(2026, 4, 30)), (date(2026, 5, 1), date(2026, 5, 31)), (date(2026, 6, 1), date(2026, 6, 10))])
        self.assertEqual(len(sub_periods(date(2026, 1, 1), date(2026, 1, 28), 'biweekly')), 2)
        self.assertEqual(remaining_sub_periods(date(2026, 4, 1), date(2027, 3, 31), 'monthly', date(2026, 10, 1)), 6)
        with self.assertRaises(ValueError):
            sub_periods(date(2026, 1, 1), date(2026, 1, 2), 'yearly')


class DemoSeedTests(TestCase):
    def test_the_demo_seed_runs_twice_and_its_structure_passes_every_check(self):
        from django.core.management import call_command
        from apps.payroll.services_salary_masters import check_structure
        call_command('seed_payroll_setup_demo')
        call_command('seed_payroll_setup_demo')
        structure = PayStructure.objects.get(code='DEMO-STAFF')
        self.assertEqual(structure.status, PayStructure.STATUS_PUBLISHED)
        self.assertEqual(check_structure(structure), [])
        self.assertEqual(structure.structure_components.count(), 7)


class PlainNumberTests(SimpleTestCase):
    def test_amounts_and_percents_never_show_exponents_or_trailing_zeros(self):
        from apps.payroll.serializers_masters import plain_number
        from apps.payroll.serializers_tax_slab import slabs_to_api
        self.assertEqual([plain_number(Decimal(v)) for v in ('10.0', '0.0000', '4.000', '12.500', '-0')], ['10', '0', '4', '12.5', '0'])
        rows = slabs_to_api([{'start': '300000.00', 'end': None, 'rate': '0.1'}])
        self.assertEqual((rows[0]['from_amount'], rows[0]['percent']), ('300000', '10'))   # not 1E+1


class PhaseOneFixTests(_SetupBase):
    def test_a_code_used_by_a_structure_cannot_be_renamed_deleted_or_switched_off_and_the_message_lists_them(self):
        self.submitted_structure('LOCKED')
        basic = next(row for row in self.api.get(f'{API}/components/', {'q': 'BASIC'}).json()['data']['results'] if row['abbreviation'] == 'BASIC')
        rename = self.api.patch(f'{API}/components/{basic["id"]}/', {'abbreviation': 'BASIC2'}, format='json')
        self.assertEqual(rename.status_code, 400)
        self.assertIn('LOCKED (Submitted)', rename.json()['message'])
        self.assertIn('components HRA, PF', rename.json()['message'])   # their formulas read BASIC
        delete = self.api.delete(f'{API}/components/{basic["id"]}/')
        self.assertEqual(delete.status_code, 400)
        self.assertIn('cannot be deleted', delete.json()['message'])
        off = self.api.patch(f'{API}/components/{basic["id"]}/', {'is_active': False}, format='json')
        self.assertIn('cannot be switched off', off.json()['message'])

    def test_an_unused_code_can_be_renamed_and_deleted(self):
        free = self.component('SPARE', formula='base * 0.01')
        renamed = self.api.patch(f'{API}/components/{free["id"]}/', {'abbreviation': 'SPARE_2'}, format='json')
        self.assertEqual(renamed.json()['data']['abbreviation'], 'SPARE_2')
        self.assertEqual(self.api.delete(f'{API}/components/{free["id"]}/').status_code, 200)

    def test_tax_rates_round_trip_from_percent_to_fraction_and_back(self):
        TaxRegime.objects.get_or_create(code='old')
        body = {'regime': 'old', 'financial_year_start': 2040, 'standard_exemption_amount': '0', 'slab_rows': [
            {'from_amount': '0', 'to_amount': '100000', 'percent': '0.5'},
            {'from_amount': '100000', 'to_amount': '500000', 'percent': '12.5'},
            {'from_amount': '500000', 'to_amount': None, 'percent': '30'}]}
        created = self.api.post(f'{API}/tax-slabs/', body, format='json').json()['data']
        stored = TaxYearConfig.objects.get(pk=created['id']).slabs
        self.assertEqual([Decimal(row['rate']) for row in stored], [Decimal('0.005'), Decimal('0.125'), Decimal('0.3')])
        self.assertEqual([row['percent'] for row in created['slabs']], ['0.5', '12.5', '30'])
        again = self.api.get(f'{API}/tax-slabs/{created["id"]}/').json()['data']['slabs']
        self.assertEqual([row['percent'] for row in again], ['0.5', '12.5', '30'])

    def test_the_database_refuses_a_second_submitted_assignment_for_the_same_employee_and_date(self):
        from django.db import IntegrityError, transaction
        from django.utils import timezone
        structure = PayStructure.objects.create(code='DBRULE', name='x', status=PayStructure.STATUS_PUBLISHED)
        kwargs = dict(employee=self.employee, pay_structure=structure, annual_ctc=Decimal('1'), effective_from=date(2026, 4, 1),
                      status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now())
        EmployeeCompensation.objects.create(**kwargs)
        with self.assertRaises(IntegrityError), transaction.atomic():
            EmployeeCompensation.objects.create(**kwargs)
        # Older salary rows (no submitted_at) are left alone, as before.
        EmployeeCompensation.objects.create(**{**kwargs, 'submitted_at': None})

    def test_rounding_setting_is_saved(self):
        PayrollSettings.objects.get_or_create()
        response = self.api.put('/api/payroll/settings/', {'formula_rounding': 'half_even', 'slip_password_pattern': '{pan_first5}{birth_year}'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(PayrollSettings.objects.first().formula_rounding, 'half_even')


class EmployeeOptionsApiTests(TestCase):
    """A payroll user can pick employees without the HR directory permission; only code and name are returned."""

    def test_payroll_view_is_enough_and_nothing_else_leaks(self):
        from rest_framework.test import APIClient
        from apps.accounts.factories import make_role, make_user
        viewer = make_user('opt-viewer@test.com', role=make_role('opt_viewer', permission_codenames=['payroll.view']))
        make_user('opt-emp@test.com', employee_id='OPT001', full_name='Fictional Picker')
        outsider = make_user('opt-out@test.com', role=make_role('opt_out', permission_codenames=['attendance.view']))
        client = APIClient()
        client.force_authenticate(viewer)
        body = client.get('/api/payroll/setup/employee-options/?q=OPT001').json()['data']
        self.assertEqual([set(row) for row in body['results']], [{'uuid', 'employee_id', 'full_name'}])
        self.assertEqual(body['results'][0]['employee_id'], 'OPT001')
        client.force_authenticate(outsider)
        self.assertEqual(client.get('/api/payroll/setup/employee-options/').status_code, 403)
