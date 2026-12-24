"""PF / EPS / statutory wages: expected values worked out by hand from the statutory rules, not from the code.

Rounding used throughout (EPFO practice): contributions to the nearest rupee, half up.
  12% of 25,000 = 3,000.  8.33% of 15,000 = 1,249.50 -> 1,250 (EPS); EPF = 3,000 - 1,250 = 1,750.
  8.33% of 25,000 = 2,082.50 -> 2,083 (EPS, only where the EPS ceiling is raised to 25,000 as well).
The EPS wage ceiling is a separate dated setting, 15,000 by default; the PF wage ceiling is 25,000 from 17 Sep 2026.
September 2026 (30 days): 1-16 Sep at the 15,000 PF ceiling (16/30), 17-30 Sep at 25,000 (14/30).
"""
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from apps.payroll.services_pf_calculation import (
    BASIS_HIGHER_WAGES, EPS_INELIGIBLE_OTHER, EPS_INELIGIBLE_WAGES, EXCLUDED_EMPLOYEE, PfSettings, calculate_pf,
)
from apps.payroll.services_pf_rules import DEFAULT_EPS_WAGE_CEILINGS, eps_ceiling_on, rule_on, rule_segments
from apps.payroll.services_statutory_wages import EXCLUDED, WAGES, EarningLine, statutory_wages

OCT_START, OCT_END = date(2026, 10, 1), date(2026, 10, 31)
AUG_START, AUG_END = date(2026, 8, 1), date(2026, 8, 31)
SEP_START, SEP_END = date(2026, 9, 1), date(2026, 9, 30)
# A company that also raises its EPS wage ceiling to 25,000 on 17 Sep 2026, with the PF ceiling.
EPS_RAISED_WITH_PF = DEFAULT_EPS_WAGE_CEILINGS + ((date(2026, 9, 17), Decimal('25000.00')),)


def pf(wages, start=OCT_START, end=OCT_END, employed=None, **settings):
    employed_start, employed_end = employed or (start, end)
    return calculate_pf(Decimal(wages), start, end, employed_start, employed_end, PfSettings(**settings))


class CeilingTests(SimpleTestCase):
    def test_rules_are_effective_dated(self):
        self.assertEqual(rule_on(date(2026, 9, 16)).wage_ceiling, Decimal('15000'))
        self.assertEqual(rule_on(date(2026, 9, 17)).wage_ceiling, Decimal('25000'))
        self.assertEqual(rule_on(date(2014, 8, 31)).wage_ceiling, Decimal('6500'))

    def test_september_2026_is_split_at_the_17th(self):
        segments = rule_segments(SEP_START, SEP_END)
        self.assertEqual([(s.start, s.end, s.days) for s in segments],
                         [(date(2026, 9, 1), date(2026, 9, 16), 16), (date(2026, 9, 17), date(2026, 9, 30), 14)])
        self.assertEqual(len(rule_segments(OCT_START, OCT_END)), 1)


class EmployeePfFromOctober2026Tests(SimpleTestCase):
    """Full months from October 2026, standard 12% rates, statutory capped wages."""

    def test_contribution_table(self):
        for wages, base, employee in [
            (10000, '10000.00', 1200), (15000, '15000.00', 1800), (20000, '20000.00', 2400),
            (25000, '25000.00', 3000), (50000, '25000.00', 3000),
        ]:
            with self.subTest(wages=wages):
                result = pf(wages)
                self.assertEqual(result.contribution_base.quantize(Decimal('0.01')), Decimal(base))
                self.assertEqual(result.employee_pf, Decimal(employee))

    def test_employer_split_for_an_eps_member_above_the_ceiling(self):
        # PF on the 25,000 PF ceiling; EPS on the 15,000 EPS ceiling: 1,250; EPF 3,000 - 1,250 = 1,750.
        result = pf(50000)
        self.assertEqual((result.employer_total, result.employer_eps, result.employer_epf),
                         (Decimal('3000'), Decimal('1250'), Decimal('1750')))
        self.assertEqual(result.employer_eps + result.employer_epf, result.employer_total)
        self.assertEqual((result.edli, result.admin), (Decimal('125'), Decimal('125')))

    def test_eps_wages_between_the_two_ceilings(self):
        # PF wages 16,000 (Basic 10,000 + Special 6,000): employee PF 1,920 = employer total; EPS on 15,000 = 1,250;
        # EPF 1,920 - 1,250 = 670.
        result = pf(16000)
        self.assertEqual((result.employee_pf, result.employer_total), (Decimal('1920'), Decimal('1920')))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('1250'), Decimal('670')))
        self.assertEqual(result.eps_wages, Decimal('15000'))

    def test_existing_member_above_the_ceiling_keeps_contributing(self):
        result = pf(60000)
        self.assertEqual(result.employee_pf, Decimal('3000'))
        self.assertEqual(result.zero_reason, '')

    def test_excluded_employee_above_the_ceiling_has_no_pf_and_says_why(self):
        result = pf(30000, membership=EXCLUDED_EMPLOYEE)
        self.assertEqual((result.employee_pf, result.employer_total), (Decimal('0'), Decimal('0')))
        self.assertEqual(result.zero_reason, 'excluded_employee')
        self.assertIn('25000', result.zero_message)

    def test_employee_without_eps_gets_the_whole_employer_share_in_epf(self):
        result = pf(50000, eps_status=EPS_INELIGIBLE_OTHER)
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('0'), Decimal('3000')))

    def test_eps_stops_at_58(self):
        result = pf(50000, date_of_birth=date(1968, 9, 30))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('0'), Decimal('3000')))

    def test_approved_higher_wages(self):
        # 12% of 40,000 = 4,800 both sides; EPS stays on the 15,000 EPS ceiling (1,250); EPF 4,800 - 1,250 = 3,550.
        result = pf(40000, contribution_basis=BASIS_HIGHER_WAGES)
        self.assertEqual((result.employee_pf, result.employer_total), (Decimal('4800'), Decimal('4800')))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('1250'), Decimal('3550')))
        self.assertEqual(result.edli, Decimal('125'))  # EDLI wages stay capped at 25,000

    def test_higher_wages_capped(self):
        result = pf(40000, contribution_basis=BASIS_HIGHER_WAGES, higher_wage_ceiling=Decimal('30000'))
        self.assertEqual(result.employee_pf, Decimal('3600'))

    def test_vpf_is_employee_only(self):
        # VPF 5% of the 25,000 base = 1,250; the employer does not match it.
        result = pf(50000, vpf_rate=Decimal('5'))
        self.assertEqual((result.vpf, result.employer_total), (Decimal('1250'), Decimal('3000')))

    def test_exempt_company_code(self):
        result = pf(50000, applicable=False, exemption_reason='Exempted establishment (order ref. X)')
        self.assertEqual((result.employee_pf, result.zero_reason), (Decimal('0'), 'company_code_exempt'))
        self.assertIn('order ref. X', result.zero_message)

    def test_mid_month_joiner_wages_are_prorated_not_the_ceiling(self):
        # Joined 16 Oct: 16 of 31 days. 50,000 x 16/31 = 25,806.45 -> capped at the full 25,000 ceiling.
        self.assertEqual(pf(50000, employed=(date(2026, 10, 16), OCT_END)).employee_pf, Decimal('3000'))
        # 20,000 x 16/31 = 10,322.58; 12% = 1,238.71 -> 1,239.
        self.assertEqual(pf(20000, employed=(date(2026, 10, 16), OCT_END)).employee_pf, Decimal('1239'))


class HistoricalCeilingTests(SimpleTestCase):
    def test_august_2026_uses_15000(self):
        result = pf(50000, AUG_START, AUG_END)
        self.assertEqual(result.employee_pf, Decimal('1800'))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('1250'), Decimal('550')))


class September2026TransitionTests(SimpleTestCase):
    """EPFO transition examples (FAQ 7 as published by commentators): PF wage 20,000 a month. The EPS ceiling stays at
    15,000 (the default): only the PF ceiling changes on 17 September."""

    def test_member_on_the_old_cap(self):
        # 15,000 x 16/30 = 8,000 + 20,000 x 14/30 = 9,333.33 -> 17,333.33. 12% = 2,080.00.
        # EPS on 15,000 (8,000 + 7,000) = 1,249.50 -> 1,250; EPF 2,080 - 1,250 = 830. EDLI 0.5% = 86.67 -> 87.
        result = pf(20000, SEP_START, SEP_END)
        self.assertEqual(result.contribution_base.quantize(Decimal('0.01')), Decimal('17333.33'))
        self.assertEqual((result.employee_pf, result.employer_total), (Decimal('2080'), Decimal('2080')))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('1250'), Decimal('830')))
        self.assertEqual(result.edli, Decimal('87'))
        self.assertEqual(len(result.segments), 2)

    def test_member_at_or_above_25000(self):
        # 8,000 + 25,000 x 14/30 = 11,666.67 -> 19,666.67; 12% = 2,360.
        self.assertEqual(pf(30000, SEP_START, SEP_END).employee_pf, Decimal('2360'))

    def test_newly_covered_from_17_september(self):
        # Excluded before (20,000 > 15,000), covered from 17 Sep: base 9,333.33 -> 1,120; EPS on 15,000 x 14/30 = 7,000
        # -> 583.10 -> 583; EPF 1,120 - 583 = 537.
        result = pf(20000, SEP_START, SEP_END, membership=EXCLUDED_EMPLOYEE)
        self.assertEqual(result.employee_pf, Decimal('1120'))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('583'), Decimal('537')))

    def test_member_outside_eps_stays_outside_while_the_eps_ceiling_is_unchanged(self):
        # Joined above the pension ceiling; the EPS ceiling did not rise, so there is no new test date: no EPS.
        result = pf(20000, SEP_START, SEP_END, contribution_basis=BASIS_HIGHER_WAGES,
                    eps_status=EPS_INELIGIBLE_WAGES, date_of_joining=date(2020, 1, 6))
        self.assertEqual(result.employee_pf, Decimal('2400'))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('0'), Decimal('2400')))


class EpsCeilingRaisedWithPfTests(SimpleTestCase):
    """A company that raises its EPS wage ceiling to 25,000 on 17 Sep 2026 as well (EPS_RAISED_WITH_PF)."""

    def test_member_on_the_old_cap(self):
        # EPS 8.33% of 17,333.33 = 1,443.87 -> 1,444; EPF 2,080 - 1,444 = 636.
        result = pf(20000, SEP_START, SEP_END, eps_wage_ceilings=EPS_RAISED_WITH_PF)
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('1444'), Decimal('636')))

    def test_above_both_ceilings(self):
        result = pf(50000, eps_wage_ceilings=EPS_RAISED_WITH_PF)
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('2083'), Decimal('917')))

    def test_newly_covered_from_17_september(self):
        # EPS 8.33% of 9,333.33 = 777.47 -> 777; EPF 1,120 - 777 = 343.
        result = pf(20000, SEP_START, SEP_END, membership=EXCLUDED_EMPLOYEE, eps_wage_ceilings=EPS_RAISED_WITH_PF)
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('777'), Decimal('343')))

    def test_higher_wage_member_newly_in_eps(self):
        # The raised pension ceiling is a new test date: 20,000 is within 25,000, so EPS from 17 Sep on 9,333.33.
        result = pf(20000, SEP_START, SEP_END, contribution_basis=BASIS_HIGHER_WAGES,
                    eps_status=EPS_INELIGIBLE_WAGES, date_of_joining=date(2020, 1, 6), eps_wage_ceilings=EPS_RAISED_WITH_PF)
        self.assertEqual(result.employee_pf, Decimal('2400'))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('777'), Decimal('1623')))


class EpsWageCeilingSettingTests(SimpleTestCase):
    def test_the_default_is_15000_and_dated(self):
        self.assertEqual(eps_ceiling_on(date(2026, 12, 1)), (date(2014, 9, 1), Decimal('15000.00')))
        self.assertEqual(eps_ceiling_on(date(2014, 8, 31))[1], Decimal('6500.00'))

    def test_a_change_inside_the_month_is_weighted_by_days(self):
        # Ceiling 25,000 from 17 Oct: (15,000 x 16 + 25,000 x 15) / 31 = 19,838.71 pensionable wages;
        # EPS 8.33% = 1,652.56 -> 1,653; EPF 3,000 - 1,653 = 1,347.
        ceilings = DEFAULT_EPS_WAGE_CEILINGS + ((date(2026, 10, 17), Decimal('25000.00')),)
        result = pf(50000, eps_wage_ceilings=ceilings)
        self.assertEqual(result.eps_wages.quantize(Decimal('0.01')), Decimal('19838.71'))
        self.assertEqual((result.employer_eps, result.employer_epf), (Decimal('1653'), Decimal('1347')))

    def test_the_pf_cap_is_not_the_eps_cap(self):
        # A lower EPS ceiling does not change PF: still 12% of 25,000.
        result = pf(50000, eps_wage_ceilings=((date(2014, 9, 1), Decimal('10000.00')),))
        self.assertEqual((result.employee_pf, result.employer_total, result.employer_eps),
                         (Decimal('3000'), Decimal('3000'), Decimal('833')))


class StatutoryWagesTests(SimpleTestCase):
    def test_excluded_allowances_within_half_are_not_added_back(self):
        lines = [EarningLine('Basic', Decimal('20000'), WAGES, is_basic=True),
                 EarningLine('HRA', Decimal('8000'), EXCLUDED, is_hra=True),
                 EarningLine('Special Allowance', Decimal('22000'), WAGES)]
        result = statutory_wages(lines, OCT_END)
        self.assertEqual((result.wages, result.add_back), (Decimal('42000'), Decimal('0')))

    def test_excluded_allowances_above_half_are_added_back(self):
        # Remuneration 40,000; excluded 30,000; half is 20,000 -> 10,000 added back to the 10,000 basic.
        lines = [EarningLine('Basic', Decimal('10000'), WAGES, is_basic=True),
                 EarningLine('HRA', Decimal('25000'), EXCLUDED, is_hra=True),
                 EarningLine('Conveyance Allowance', Decimal('5000'), EXCLUDED)]
        result = statutory_wages(lines, OCT_END)
        self.assertEqual((result.add_back, result.wages), (Decimal('10000'), Decimal('20000')))

    def test_before_the_labour_codes_the_legacy_basic_basis_applies(self):
        lines = [EarningLine('Basic', Decimal('20000'), WAGES, is_basic=True),
                 EarningLine('Special Allowance', Decimal('22000'), WAGES)]
        self.assertEqual(statutory_wages(lines, date(2025, 10, 31)).wages, Decimal('20000'))
