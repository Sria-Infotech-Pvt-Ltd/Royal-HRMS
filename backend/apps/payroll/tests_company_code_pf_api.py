"""Company Code Config PF override (save, field errors, approval, scope, reset, inheritance, history), employee PF
settings, the removed CTC-includes switches, and the old company-code endpoint no longer changing PF values."""
import datetime
from decimal import Decimal

from django.urls import reverse

from apps.accounts.models import AuditLog
from apps.payroll.engine.legacy import _run_payroll_processing
from apps.payroll.models import (
    BranchPayrollConfig, BranchPayrollConfigRevision, EmployeePayslip, EmployeePFSettings, PayrollCycle,
)
from apps.payroll.services_company_code_pf import effective_configuration
from apps.payroll.testing_ctc_fixtures import CtcFixture

D = Decimal


class CompanyCodePfOverrideTests(CtcFixture):
    def _put(self, branch=None, **body):
        return self.client.put(
            reverse('company-code-pf', args=[(branch or self.branch_a).pk]), body, format='json',
        )

    def _effective(self, branch=None):
        response = self.client.get(reverse('company-code-pf', args=[(branch or self.branch_a).pk]))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']

    def test_without_an_override_every_value_comes_from_the_system(self):
        effective = self._effective()['effective']
        self.assertEqual(D(effective['employee_rate']['value']), D('12'))
        self.assertEqual(effective['employee_rate']['source'], 'system_default')
        self.assertEqual(D(effective['wage_ceiling']['value']), D('25000'))   # in force since 17 Sep 2026
        # The EPS (pension) wage ceiling is the company's dated setting, 15,000 by default, separate from the PF cap.
        self.assertEqual(D(effective['pension_wage_ceiling']['value']), D('15000'))
        self.assertEqual(effective['pension_wage_ceiling']['source'], 'company')
        self.assertNotIn('employer_pf_in_ctc', effective)   # employer PF is always on top of CTC

    def test_a_valid_override_is_saved_as_a_dated_revision_with_an_audit_entry(self):
        response = self._put(
            pf_applicability='applicable', effective_from='2026-10-01', override_reason='Board note 14.',
        )
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()['data']
        self.assertEqual(data['effective']['applicable'], {'value': True, 'source': 'company_code'})
        self.assertEqual(data['override_effective_from'], '2026-10-01')
        self.assertEqual(BranchPayrollConfigRevision.objects.filter(branch_config__branch=self.branch_a).count(), 1)
        audit = AuditLog.objects.get(action='company_code_pf_override_saved')
        self.assertEqual(audit.changes['to']['pf_applicability'], 'applicable')
        self.assertEqual(audit.changes['effective_from'], '2026-10-01')

    def test_the_removed_employer_pf_in_ctc_value_is_ignored(self):
        # An older screen may still send it: it is neither stored nor shown, and pay is unchanged.
        response = self._put(pf_applicability='applicable', employer_pf_in_ctc=True, effective_from='2026-10-01',
                             override_reason='Board note 14.')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn('employer_pf_in_ctc', response.json()['data']['override'])
        revision = BranchPayrollConfigRevision.objects.get(branch_config__branch=self.branch_a)
        self.assertNotIn('employer_pf_in_ctc', revision.pf_settings)

    def test_moving_an_override_to_an_earlier_date_applies_it_from_then_and_shows_the_new_date(self):
        values = dict(pf_applicability='applicable', override_reason='Board note 14.')
        self.assertEqual(self._put(effective_from='2026-12-01', **values).status_code, 200)
        response = self._put(effective_from='2026-11-01', **values)   # same values, earlier date
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['data']['override_effective_from'], '2026-11-01')
        self.assertEqual(self._effective()['override_effective_from'], '2026-11-01')   # kept after a reload
        november = effective_configuration(self.branch_a, as_of=datetime.date(2026, 11, 15))['effective']
        self.assertEqual(november['applicable'], {'value': True, 'source': 'company_code'})

    def test_a_rate_the_rules_do_not_allow_returns_a_field_error_and_saves_nothing(self):
        response = self._put(pf_employee_rate='8', pf_employer_rate='8', effective_from='2026-10-01',
                             override_reason='Test')
        self.assertEqual(response.status_code, 400)
        errors = response.json()['data']['errors']
        self.assertIn('pf_employee_rate', errors)
        self.assertFalse(BranchPayrollConfigRevision.objects.exists())

    def test_the_effective_date_is_required(self):
        response = self._put(pf_applicability='applicable')
        self.assertEqual(response.status_code, 400)
        self.assertIn('effective_from', response.json()['data']['errors'])

    def test_a_non_standard_configuration_needs_a_reason(self):
        response = self._put(pf_applicability='exempt', effective_from='2026-10-01')
        self.assertEqual(response.status_code, 400)
        self.assertIn('override_reason', response.json()['data']['errors'])

    def test_a_non_standard_configuration_needs_a_settings_administrator(self):
        self.client.force_authenticate(user=self.payroll_a)
        response = self._put(pf_applicability='exempt', effective_from='2026-10-01',
                             override_reason='Exempted establishment, order ref 7')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(BranchPayrollConfigRevision.objects.exists())

    def test_a_payroll_user_cannot_change_another_company_code(self):
        self.client.force_authenticate(user=self.payroll_a)
        response = self._put(branch=self.branch_b, pf_applicability='applicable', effective_from='2026-10-01')
        self.assertEqual(response.status_code, 404)
        self.assertFalse(BranchPayrollConfig.objects.filter(branch=self.branch_b).exists())

    def test_a_date_inside_released_payroll_is_refused(self):
        self._cycle(status=PayrollCycle.STATUS_PAID)   # November 2026, released
        response = self._put(pf_applicability='applicable', effective_from='2026-11-15')
        self.assertEqual(response.status_code, 400)
        self.assertIn('2026-11-30', response.json()['data']['errors']['effective_from'])

    def test_reset_returns_every_value_to_the_system_default_and_keeps_history(self):
        self._put(pf_applicability='exempt', effective_from='2026-10-01', override_reason='Exempted, order ref 7')
        response = self.client.post(reverse('company-code-pf-reset', args=[self.branch_a.pk]),
                                    {'effective_from': '2026-11-01'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()['data']
        self.assertTrue(data['effective']['applicable']['value'])
        self.assertEqual(data['effective']['applicable']['source'], 'system_default')
        self.assertEqual([row['effective_from'] for row in data['history']], ['2026-10-01', '2026-11-01'])

    def test_saving_an_override_marks_the_company_codes_draft_payslips_outdated(self):
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        self._put(pf_applicability='exempt', effective_from='2026-11-01',
                  override_reason='Exempted establishment, order ref 7')
        slip = EmployeePayslip.objects.get(cycle=cycle)
        self.assertTrue(slip.is_outdated)
        _run_payroll_processing(cycle)
        slip.refresh_from_db()
        # Exempt: no PF. Gross is the monthly CTC 50,000 either way (employer contributions are on top of CTC).
        self.assertEqual((slip.gross_earnings, slip.pf_employee, slip.is_outdated), (D('50000'), D('0'), False))

    def test_the_old_company_code_endpoint_cannot_change_pf_values(self):
        config = BranchPayrollConfig.objects.create(branch=self.branch_a)
        response = self.client.put(reverse('branch-config-detail', args=[config.pk]),
                                   {'pf_employee_rate': '5', 'pf_wage_ceiling': '9000'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        config.refresh_from_db()
        self.assertEqual((config.pf_employee_rate, config.pf_wage_ceiling), (None, None))


class EmployeePfAndPolicyTests(CtcFixture):
    def test_excluding_an_employee_needs_a_reason_and_is_audited(self):
        url = reverse('employee-pf-settings', args=[self.employee.pk])
        refused = self.client.put(url, {'pf_membership': 'excluded'}, format='json')
        self.assertEqual(refused.status_code, 400)
        self.assertIn('reason', refused.json()['data']['errors'])
        saved = self.client.put(url, {'pf_membership': 'excluded', 'reason': 'Joined above the ceiling, form 11'},
                                format='json')
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(EmployeePFSettings.objects.get(employee=self.employee).pf_membership, 'excluded')
        self.assertTrue(AuditLog.objects.filter(action='employee_pf_settings_saved').exists())

    def test_an_excluded_employee_above_the_ceiling_pays_no_pf_and_the_reason_is_recorded(self):
        EmployeePFSettings.objects.create(employee=self.employee, pf_membership='excluded', reason='Form 11')
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        slip = EmployeePayslip.objects.get(cycle=cycle)
        self.assertEqual((slip.pf_employee, slip.pf_employer), (D('0'), D('0')))
        self.assertTrue(slip.calculation_details['pf']['zero_reason'])
        # Employer contributions are on top of CTC, so gross = monthly CTC.
        self.assertEqual(slip.gross_earnings, D('50000'))

    def test_the_removed_ctc_includes_switches_cannot_be_changed_through_the_api(self):
        response = self.client.put(reverse('payroll-settings'), {'ctc_includes_gratuity': True}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn('ctc_includes_gratuity', response.json()['data'])
        self.assertFalse(AuditLog.objects.filter(action='payroll_ctc_policy_changed').exists())

    def test_an_employee_reaching_58_stops_eps_and_the_whole_employer_share_goes_to_epf(self):
        from apps.accounts.models import EmployeeProfile

        EmployeeProfile.objects.update_or_create(
            user=self.employee, defaults={'date_of_birth': datetime.date(1968, 6, 1)},
        )
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        slip = EmployeePayslip.objects.get(cycle=cycle)
        self.assertEqual((slip.pf_eps_employer, slip.pf_epf_employer), (D('0'), D('3000')))
