"""Income tax inputs over the API: previous employer income, proofs, the declaration window and the regime lock, with who may do what."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.payroll.models import EmployeeTaxDeclaration, TaxProofSubmission, TaxSection
from apps.payroll.models_tax_declaration import TaxDeclarationWindow
from apps.payroll.services_slip_tax import year_position

BASE = '/api/payroll'


class TaxInputsApiTests(TestCase):
    def setUp(self):
        cache.clear()
        TaxSection.objects.get_or_create(code='80C', defaults={'name': 'Fictional savings section', 'applicable_regime_codes': ['old'], 'cap_amount': Decimal('150000')})
        self.admin = make_user('ti-admin@test.com', role=make_role('ti_admin', permission_codenames=['payroll.view', 'payroll.edit']))
        self.viewer = make_user('ti-viewer@test.com', role=make_role('ti_viewer', permission_codenames=['payroll.view']))
        self.reviewer = make_user('ti-hr@test.com', role=make_role('ti_hr', permission_codenames=['tax_declarations.approve']))
        self.employee = make_user('ti-emp@test.com', employee_id='TI001', full_name='Fictional Filer', date_of_joining=date(2025, 1, 1))
        self.fy = year_position(timezone.localdate()).financial_year_start

    def api_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def test_previous_employer_income_needs_edit_to_write_and_view_to_read(self):
        body = {'employee': str(self.employee.pk), 'financial_year_start': self.fy, 'income': '500000', 'tax_deducted': '20000'}
        self.assertEqual(self.api_for(self.viewer).post(f'{BASE}/setup/previous-employer-income/', body, format='json').status_code, 403)
        self.assertEqual(self.api_for(self.admin).post(f'{BASE}/setup/previous-employer-income/', body, format='json').status_code, 201)
        listing = self.api_for(self.viewer).get(f'{BASE}/setup/previous-employer-income/').json()['data']['results']
        self.assertEqual([(row['employee_code'], row['income']) for row in listing], [('TI001', '500000.00')])
        self.assertEqual(self.api_for(self.employee).get(f'{BASE}/setup/previous-employer-income/').status_code, 403)

    def test_previous_employer_income_boundaries(self):
        client = self.api_for(self.admin)
        for bad in ({'income': '-1'}, {'income': 'abc'}, {'income': '1000', 'tax_deducted': '2000'}, {'financial_year_start': 1999}):
            body = {'employee': str(self.employee.pk), 'financial_year_start': self.fy, 'income': '1000', 'tax_deducted': '0', **bad}
            self.assertEqual(client.post(f'{BASE}/setup/previous-employer-income/', body, format='json').status_code, 400, bad)

    def test_employee_proof_then_hr_review(self):
        TaxDeclarationWindow.objects.create(financial_year_start=self.fy, declaration_open_from=date(2020, 1, 1), declaration_open_to=date(2020, 1, 2),
                                            proof_open_from=timezone.localdate() - timedelta(days=1), proof_open_to=timezone.localdate() + timedelta(days=30))
        submitted = self.api_for(self.employee).post(f'{BASE}/tax-declarations/me/proofs/', {'section_code': '80C', 'declared_amount': '90000'}, format='json')
        self.assertEqual(submitted.status_code, 201, submitted.content)
        proof_id = submitted.json()['data']['id']
        self.assertEqual(self.api_for(self.admin).get(f'{BASE}/setup/tax-proofs/').status_code, 403)       # payroll.edit is not the HR review permission
        queue = self.api_for(self.reviewer).get(f'{BASE}/setup/tax-proofs/?status=pending').json()['data']['results']
        self.assertEqual([(row['employee_code'], row['declared_amount']) for row in queue], [('TI001', '90000.00')])
        self.assertEqual(self.api_for(self.reviewer).post(f'{BASE}/setup/tax-proofs/{proof_id}/reject/', {}, format='json').status_code, 400)   # reason needed
        self.assertEqual(self.api_for(self.reviewer).post(f'{BASE}/setup/tax-proofs/{proof_id}/approve/', {'approved_amount': '95000'}, format='json').status_code, 400)
        approved = self.api_for(self.reviewer).post(f'{BASE}/setup/tax-proofs/{proof_id}/approve/', {'approved_amount': '70000'}, format='json')
        self.assertEqual((approved.status_code, approved.json()['data']['approved_amount']), (200, '70000.00'))
        self.assertEqual(TaxProofSubmission.objects.get(pk=proof_id).status, 'approved')

    def test_proof_bad_input(self):
        client = self.api_for(self.employee)
        for body in ({'section_code': '80C', 'declared_amount': '-5'}, {'section_code': '80C', 'declared_amount': 'abc'}, {'section_code': 'NOPE', 'declared_amount': '5'}, {}):
            self.assertEqual(client.post(f'{BASE}/tax-declarations/me/proofs/', body, format='json').status_code, 400, body)

    def test_window_and_the_regime_lock(self):
        today = timezone.localdate()
        body = {'financial_year_start': self.fy, 'declaration_open_from': str(today), 'declaration_open_to': str(today),
                'proof_open_from': str(today), 'proof_open_to': str(today), 'regime_lock_date': str(today - timedelta(days=1))}
        self.assertEqual(self.api_for(self.viewer).post(f'{BASE}/setup/tax-windows/', body, format='json').status_code, 403)
        self.assertEqual(self.api_for(self.admin).post(f'{BASE}/setup/tax-windows/', {**body, 'proof_open_to': str(today - timedelta(days=2))}, format='json').status_code, 400)
        self.assertEqual(self.api_for(self.admin).post(f'{BASE}/setup/tax-windows/', body, format='json').status_code, 201)
        employee = self.api_for(self.employee)
        self.assertEqual(employee.get(f'{BASE}/tax-declarations/me/').status_code, 200)
        locked = employee.patch(f'{BASE}/tax-declarations/me/', {'tax_regime': 'old'}, format='json')
        self.assertEqual(locked.status_code, 409)
        self.assertIn('was locked on', locked.json()['message'])
        self.assertEqual(EmployeeTaxDeclaration.objects.get(employee=self.employee).tax_regime, 'new')      # default stays: new regime
        self.api_for(self.admin).post(f'{BASE}/setup/tax-windows/', {**body, 'regime_lock_date': str(today)}, format='json')   # lock moved: still open today
        self.assertEqual(employee.patch(f'{BASE}/tax-declarations/me/', {'tax_regime': 'old'}, format='json').status_code, 200)
