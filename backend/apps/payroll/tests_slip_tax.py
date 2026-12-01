"""Income tax on salary slips (shadow): the projection, regimes, previous employer income, one-off pay, revisions, exemption proofs and
the year adding up to the annual tax. Fictional slabs and people. Reference figures come from `reference_tax` below (a plain slab loop
written separately from the engine) and from hand-worked numbers in the comments."""
from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.payroll.models import EmployeeTaxDeclaration, PayrollSettings, TaxProofSubmission, TaxSection
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.models_salary_slip import AdditionalSalary
from apps.payroll.models_tax_declaration import TaxDeclarationWindow
from apps.payroll.models_tax_previous import PreviousEmployerIncome
from apps.payroll.models_tax_year import TaxRegime, TaxYearConfig
from apps.payroll.services_salary_masters import MastersError
from apps.payroll.services_salary_slip import create_slip
from apps.payroll.services_tax_inputs import regime_lock_message, review_proof, save_previous_income, submit_proof

D = Decimal
FY = 2026


def half_up(value: Decimal) -> Decimal:
    return value.quantize(D('1'), rounding=ROUND_HALF_UP)


def reference_tax(income: Decimal, standard: Decimal, slabs: list, rebate_threshold: Decimal = D('0'), rebate_max: Decimal | None = None) -> Decimal:
    """Plain slab loop with a 4% cess, written out here so the expected figures do not come from the engine."""
    taxable = max(D('0'), income - standard)
    tax = D('0')
    for start, end, rate in slabs:
        if taxable > start:
            tax += (min(taxable, end) if end is not None else taxable) - start and ((min(taxable, end) if end is not None else taxable) - start) * rate
    if rebate_threshold:
        tax = tax - min(tax, rebate_max if rebate_max is not None else tax) if taxable <= rebate_threshold else min(tax, taxable - rebate_threshold)
    return half_up(tax * D('1.04'))


NEW_SLABS = [(D('0'), D('300000'), D('0')), (D('300000'), D('700000'), D('0.05')), (D('700000'), D('1000000'), D('0.10')),
             (D('1000000'), D('1200000'), D('0.15')), (D('1200000'), D('1500000'), D('0.20')), (D('1500000'), None, D('0.30'))]
OLD_SLABS = [(D('0'), D('250000'), D('0')), (D('250000'), D('500000'), D('0.05')), (D('500000'), D('1000000'), D('0.20')), (D('1000000'), None, D('0.30'))]


def stored(slabs):
    return [{'start': str(a), 'end': None if b is None else str(b), 'rate': str(r), 'condition': ''} for a, b, r in slabs]


def month_dates(year: int, month: int):
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


FY_MONTHS = [(2026, m) for m in range(4, 13)] + [(2027, m) for m in range(1, 4)]


class TaxBase(TestCase):
    def setUp(self):
        cache.clear()
        settings, _ = PayrollSettings.objects.get_or_create()
        settings.payroll_based_on, settings.net_pay_rounding = 'leave', 'none'
        settings.save()
        self.admin = make_user('tax-admin@test.com')
        new_regime, _ = TaxRegime.objects.get_or_create(code='new')
        old_regime, _ = TaxRegime.objects.get_or_create(code='old')
        TaxSection.objects.get_or_create(code='80C', defaults={'name': 'Fictional savings section', 'applicable_regime_codes': ['old'], 'cap_amount': D('150000')})
        self.charges = [{'name': 'Health and education cess', 'percent_of_tax': '4'}]
        TaxYearConfig.objects.create(regime=new_regime, financial_year_start=FY, name='New (fictional, verify with CA)', slabs=stored(NEW_SLABS),
                                     standard_deduction=D('75000'), rebate_threshold=D('700000'), rebate_max=D('20000'), cess_rate=D('0.04'),
                                     other_charges=self.charges)
        TaxYearConfig.objects.create(regime=old_regime, financial_year_start=FY, name='Old (fictional, verify with CA)', slabs=stored(OLD_SLABS),
                                     standard_deduction=D('50000'), rebate_threshold=D('0'), cess_rate=D('0.04'), other_charges=self.charges)
        PayComponent.objects.create(code='SAL', name='Salary', category='earning', calculation_method='formula', formula='base',
                                    depends_on_payment_days=False, is_taxable=True, status='published')
        PayComponent.objects.create(code='BONUS', name='Bonus', category='earning', calculation_method='fixed', is_taxable=True, status='published')
        PayComponent.objects.create(code='TDS', name='Income tax', category='deduction', calculation_method='fixed', is_taxable=False,
                                    variable_based_on_taxable_salary=True, status='published')
        self.structure = PayStructure.objects.create(code='TAXSTD', name='Tax test', status=PayStructure.STATUS_PUBLISHED)
        for order, code in enumerate(('SAL', 'TDS')):
            PayStructureComponent.objects.create(structure=self.structure, component_code=code, order=order)
        self.employee = make_user('tax-emp@test.com', employee_id='TX001', full_name='Fictional Taxpayer', date_of_joining=date(2025, 1, 1))

    def assign(self, base, from_date=date(2026, 1, 1), employee=None):
        return EmployeeCompensation.objects.create(
            employee=employee or self.employee, pay_structure=self.structure, annual_ctc=D(base) * 12, base=D(base), effective_from=from_date,
            status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now())

    def slip(self, year, month, employee=None):
        start, end = month_dates(year, month)
        return create_slip(employee or self.employee, start, end, self.admin)

    def tds(self, slip) -> Decimal:
        return slip.lines.get(component_code='TDS').amount

    def run_months(self, months, employee=None) -> list:
        return [self.slip(y, m, employee) for y, m in months]


class FullYearTests(TaxBase):
    def test_new_regime_year_adds_up_to_the_annual_tax(self):
        self.assign(100000)
        slips = self.run_months(FY_MONTHS)
        annual = reference_tax(D('1200000'), D('75000'), NEW_SLABS, D('700000'), D('20000'))
        self.assertEqual(annual, D('71500'))                                   # taxable 1,125,000: 68,750 slab tax + 4% cess 2,750
        deducted, expected = D('0'), []
        for months_left in range(12, 0, -1):
            part = half_up((annual - deducted) / months_left)
            expected.append(part)
            deducted += part
        self.assertEqual([self.tds(s) for s in slips], expected)
        self.assertEqual(sum(expected, D('0')), annual)
        self.assertEqual(self.tds(slips[0]), D('5958'))                        # 71,500 / 12 = 5,958.33
        self.assertEqual(self.tds(slips[-1]), expected[-1])                    # the last month takes the exact remainder
        self.assertEqual(slips[0].net_pay, slips[0].gross_pay - self.tds(slips[0]))

    def test_the_sheet_shows_every_step(self):
        self.assign(100000)
        sheet = self.slip(2026, 4).tax_sheet
        self.assertEqual((sheet['regime'], sheet['remaining_months'], sheet['projected_income']), ('new', 12, '1200000.00'))
        self.assertEqual((sheet['exemptions_total'], sheet['standard_deduction'], sheet['taxable_income']), ('0.00', '75000.00', '1125000.00'))
        self.assertEqual((sheet['slab_tax'], sheet['cess'], sheet['annual_tax']), ('68750.00', '2750.00', '71500.00'))
        self.assertEqual((sheet['tax_already_deducted'], sheet['this_month_tax']), ('0.00', '5958.00'))
        sheet = self.slip(2026, 5).tax_sheet
        self.assertEqual((sheet['earned_so_far'], sheet['tax_already_deducted'], sheet['remaining_months']), ('100000.00', '5958.00', 11))

    def test_income_just_above_the_rebate_threshold_gets_marginal_relief(self):
        self.assign(D('65000'))                                                # 780,000 a year: taxable 705,000
        sheet = self.slip(2026, 4).tax_sheet
        self.assertEqual(sheet['annual_tax'], '5200.00')                       # slab tax 20,500 but 5,000 above the threshold + 4% cess
        self.assertEqual(sheet['rebate'], '15500.00')
        below = make_user('tax-low@test.com', employee_id='TX002', date_of_joining=date(2025, 1, 1))
        self.assign(D('62500'), employee=below)                                # 750,000 a year: taxable 675,000, inside the rebate
        self.assertEqual(self.slip(2026, 4, below).tax_sheet['annual_tax'], '0.00')


class JoinerAndOneOffTests(TaxBase):
    def test_mid_year_joiner_with_previous_employer_income(self):
        joiner = make_user('tax-join@test.com', employee_id='TX003', date_of_joining=date(2026, 10, 1))
        self.assign(100000, date(2026, 10, 1), joiner)
        save_previous_income(joiner, FY, D('600000'), D('20000'), 'fictional', self.admin)
        sheet = self.slip(2026, 10, joiner).tax_sheet
        self.assertEqual(sheet['remaining_months'], 6)
        self.assertEqual((sheet['previous_employer_income'], sheet['projected_income']), ('600000.00', '1200000.00'))   # 600,000 + 6 x 100,000
        self.assertEqual((sheet['annual_tax'], sheet['tax_already_deducted']), ('71500.00', '20000.00'))
        self.assertEqual(sheet['this_month_tax'], '8583.00')                   # (71,500 - 20,000) / 6 = 8,583.33

    def test_a_bonus_flagged_for_full_tax_is_taxed_in_that_month(self):
        self.assign(100000)
        self.run_months(FY_MONTHS[:8])                                         # April to November
        AdditionalSalary.objects.create(employee=self.employee, component=PayComponent.objects.get(code='BONUS'), amount=D('300000'),
                                        payroll_date=date(2026, 12, 15), status='submitted', deduct_full_tax_on_selected_payroll_date=True)
        december = self.slip(2026, 12)
        with_bonus = reference_tax(D('1500000'), D('75000'), NEW_SLABS, D('700000'), D('20000'))
        without = reference_tax(D('1200000'), D('75000'), NEW_SLABS, D('700000'), D('20000'))
        already = sum((self.tds(s) for s in self.run_slips_before(12)), D('0'))
        spread = half_up((without - already) / 4)                              # December to March
        self.assertEqual(self.tds(december), spread + (with_bonus - without))  # the whole extra tax lands in December
        self.assertEqual(december.tax_sheet['one_off_full_tax'], '300000.00')
        january = self.slip(2027, 1)
        self.assertEqual(self.tds(january), half_up((with_bonus - already - self.tds(december)) / 3))   # later months only spread what is left

    def run_slips_before(self, month):
        from apps.payroll.models_salary_slip import SalarySlip
        return list(SalarySlip.objects.filter(employee=self.employee, period_start__lt=date(2026, month, 1)))

    def test_a_bonus_not_flagged_is_spread_over_the_months_left(self):
        self.assign(100000)
        self.run_months(FY_MONTHS[:8])
        AdditionalSalary.objects.create(employee=self.employee, component=PayComponent.objects.get(code='BONUS'), amount=D('300000'),
                                        payroll_date=date(2026, 12, 15), status='submitted')
        december = self.slip(2026, 12)
        with_bonus = reference_tax(D('1500000'), D('75000'), NEW_SLABS, D('700000'), D('20000'))
        already = sum((self.tds(s) for s in self.run_slips_before(12)), D('0'))
        self.assertEqual(self.tds(december), half_up((with_bonus - already) / 4))
        self.assertEqual(december.tax_sheet['one_off_full_tax'], '0.00')

    def test_a_mid_year_salary_revision_changes_the_remaining_months(self):
        self.assign(100000)
        self.run_months(FY_MONTHS[:6])                                         # April to September
        self.assign(120000, date(2026, 10, 1))
        october = self.slip(2026, 10)
        annual = reference_tax(D('600000') + D('6') * D('120000'), D('75000'), NEW_SLABS, D('700000'), D('20000'))
        already = sum((self.tds(s) for s in self.run_slips_before(10)), D('0'))
        self.assertEqual(october.tax_sheet['projected_income'], '1320000.00')
        self.assertEqual(self.tds(october), half_up((annual - already) / 6))


class OldRegimeAndProofTests(TaxBase):
    def setUp(self):
        super().setUp()
        self.declaration = EmployeeTaxDeclaration.objects.create(employee=self.employee, financial_year_start=FY, tax_regime='old',
                                                                 declared_investments={'80C': 150000})
        TaxDeclarationWindow.objects.create(financial_year_start=FY, declaration_open_from=date(2026, 4, 1), declaration_open_to=date(2026, 6, 30),
                                            proof_open_from=date(2026, 12, 1), proof_open_to=date(2027, 1, 31))
        self.assign(100000)

    def cap_80c(self) -> Decimal:
        return TaxSection.objects.get(code='80C').cap_amount

    def test_declared_exemptions_count_until_the_proof_cutoff(self):
        sheet = self.slip(2026, 4).tax_sheet
        exempt = min(D('150000'), self.cap_80c())
        self.assertEqual((sheet['regime'], sheet['exemption_basis'], sheet['exemptions_total']), ('old', 'declared', f'{exempt:.2f}'))
        self.assertEqual(sheet['annual_tax'], f"{reference_tax(D('1200000') - exempt, D('50000'), OLD_SLABS):.2f}")

    def test_a_lower_approved_proof_raises_the_tax_in_the_remaining_months(self):
        slips = self.run_months(FY_MONTHS[:10])                                # April to January: declared amounts
        declared_tax = reference_tax(D('1200000') - min(D('150000'), self.cap_80c()), D('50000'), OLD_SLABS)
        proof = submit_proof(self.declaration, '80C', D('150000'), self.employee, today=date(2026, 12, 15))
        review_proof(proof, self.admin, True, D('100000'))                     # HR approves only 100,000
        proven_tax = reference_tax(D('1200000') - D('100000'), D('50000'), OLD_SLABS)
        self.assertGreater(proven_tax, declared_tax)
        february = self.slip(2027, 2)
        already = sum((self.tds(s) for s in slips), D('0'))
        self.assertEqual(february.tax_sheet['exemption_basis'], 'approved_proofs')
        self.assertEqual(february.tax_sheet['exemptions_total'], '100000.00')
        self.assertEqual(self.tds(february), half_up((proven_tax - already) / 2))
        self.assertGreater(self.tds(february), slips[-1].lines.get(component_code='TDS').amount)
        march = self.slip(2027, 3)
        self.assertEqual(already + self.tds(february) + self.tds(march), proven_tax)      # the year adds up to the tax on the approved amount

    def test_without_an_approved_proof_the_exemption_is_gone_after_the_cutoff(self):
        february = self.slip(2027, 2)
        self.assertEqual((february.tax_sheet['exemption_basis'], february.tax_sheet['exemptions_total']), ('approved_proofs', '0.00'))


class InputRulesTests(TaxBase):
    def test_regime_lock_after_the_lock_date(self):
        TaxDeclarationWindow.objects.create(financial_year_start=FY, declaration_open_from=date(2026, 4, 1), declaration_open_to=date(2026, 6, 30),
                                            proof_open_from=date(2026, 12, 1), proof_open_to=date(2027, 1, 31), regime_lock_date=date(2026, 7, 31))
        self.assertEqual(regime_lock_message(FY, date(2026, 7, 31)), '')
        self.assertIn('was locked on 2026-07-31', regime_lock_message(FY, date(2026, 8, 1)))

    def test_proof_rules(self):
        declaration = EmployeeTaxDeclaration.objects.create(employee=self.employee, financial_year_start=FY, tax_regime='old')
        TaxDeclarationWindow.objects.create(financial_year_start=FY, declaration_open_from=date(2026, 4, 1), declaration_open_to=date(2026, 6, 30),
                                            proof_open_from=date(2026, 12, 1), proof_open_to=date(2027, 1, 31))
        with self.assertRaises(MastersError):
            submit_proof(declaration, '80C', D('1000'), self.employee, today=date(2026, 6, 1))            # window closed
        with self.assertRaises(MastersError):
            submit_proof(declaration, 'NOPE', D('1000'), self.employee, today=date(2026, 12, 5))          # not a section
        proof = submit_proof(declaration, '80C', D('1000'), self.employee, today=date(2026, 12, 5))
        with self.assertRaises(MastersError):
            review_proof(proof, self.admin, False)                                                         # a rejection needs a reason
        with self.assertRaises(MastersError):
            review_proof(proof, self.admin, True, D('2000'))                                               # more than declared
        self.assertEqual(review_proof(proof, self.admin, False, remarks='Receipt unreadable').status, TaxProofSubmission.STATUS_REJECTED)
        with self.assertRaises(MastersError):
            review_proof(proof, self.admin, True)                                                          # already decided

    def test_previous_income_rules(self):
        with self.assertRaises(MastersError):
            save_previous_income(self.employee, FY, D('-1'), D('0'), '', self.admin)
        with self.assertRaises(MastersError):
            save_previous_income(self.employee, FY, D('1000'), D('2000'), '', self.admin)
        save_previous_income(self.employee, FY, D('1000'), D('100'), '', self.admin)
        save_previous_income(self.employee, FY, D('2000'), D('200'), '', self.admin)                       # saving again replaces it
        self.assertEqual(PreviousEmployerIncome.objects.get(employee=self.employee).income, D('2000'))

    def test_no_slab_for_the_year_stops_the_slip_instead_of_deducting_nothing(self):
        self.assign(100000)
        TaxYearConfig.objects.all().delete()
        with self.assertRaises(MastersError) as raised:
            self.slip(2026, 4)
        self.assertIn('No income tax slab is set up', raised.exception.problems[0])


class TaxSheetAccessTests(TaxBase):
    def test_only_payroll_view_and_the_employee_can_read_the_sheet(self):
        self.assign(100000)
        slip = self.slip(2026, 4)
        url = f'/api/payroll/tax-sheets/{slip.pk}/'
        viewer = make_user('tax-view@test.com', role=make_role('tax_view', permission_codenames=['payroll.view']))
        stranger = make_user('tax-stranger@test.com', role=make_role('tax_stranger', permission_codenames=['attendance.view']))
        for who, status in ((viewer, 200), (self.employee, 200), (stranger, 403)):
            client = APIClient()
            client.force_authenticate(who)
            self.assertEqual(client.get(url).status_code, status, who.email)
        client = APIClient()
        client.force_authenticate(viewer)
        self.assertEqual(client.get(url).json()['data']['sheet']['annual_tax'], '71500.00')


class ShadowTaxComparisonTests(TaxBase):
    """The tax line is compared with live payroll's income tax column like any other component (mapped by default: income_tax -> TDS)."""

    def test_tax_difference_against_live_is_listed_and_flagged(self):
        from apps.payroll.services_shadow_compare import compare_amounts, component_map
        self.assertEqual(component_map().get('income_tax'), 'TDS')
        rows = compare_amounts('TX001', {'income_tax': D('5000')}, {'TDS': D('5958')}, {'income_tax': 'TDS'}, D('1'))
        tax_row = next(row for row in rows if row['component'] == 'TDS')
        self.assertEqual((tax_row['difference'], tax_row['flagged']), (D('958'), True))
        self.assertFalse(next(row for row in compare_amounts('TX001', {'income_tax': D('5958.50')}, {'TDS': D('5958')}, {'income_tax': 'TDS'}, D('1'))
                              if row['component'] == 'TDS')['flagged'])
