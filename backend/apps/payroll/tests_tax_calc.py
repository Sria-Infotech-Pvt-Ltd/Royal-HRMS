"""Income tax arithmetic (pure). Every rate here is FICTIONAL test data passed in as rules, and every expected figure is worked out by
hand in the comment beside it: taxable income, slab by slab, then rebate, surcharge, cess."""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.payroll.tax_calc import TaxRules, annual_tax, monthly_tax, slab_tax

D = Decimal
SLABS = ((D('0'), D('300000'), D('0')), (D('300000'), D('700000'), D('0.05')), (D('700000'), D('1000000'), D('0.10')),
         (D('1000000'), D('1200000'), D('0.15')), (D('1200000'), D('1500000'), D('0.20')), (D('1500000'), None, D('0.30')))
RULES = TaxRules(
    slabs=SLABS, standard_deduction=D('75000'), rebate_threshold=D('700000'), rebate_max=D('20000'), rebate_marginal_relief=True,
    surcharge_bands=((D('5000000'), D('0.10')), (D('10000000'), D('0.15'))), surcharge_marginal_relief=True, cess_percent=D('4'),
)


class SlabTests(SimpleTestCase):
    def test_slab_by_slab(self):
        self.assertEqual(slab_tax(D('300000'), SLABS), D('0'))
        self.assertEqual(slab_tax(D('700000'), SLABS), D('20000'))                 # 400,000 x 5%
        self.assertEqual(slab_tax(D('1000000'), SLABS), D('50000'))                # 20,000 + 300,000 x 10%
        self.assertEqual(slab_tax(D('1125000'), SLABS), D('68750'))                # 50,000 + 125,000 x 15%


class AnnualTaxTests(SimpleTestCase):
    def test_plain_year_with_cess(self):
        result = annual_tax(D('1075000'), RULES)                                   # 1,075,000 - 75,000 = 1,000,000 taxable
        self.assertEqual((result.taxable_income, result.slab_tax, result.rebate, result.surcharge), (D('1000000'), D('50000'), D('0'), D('0')))
        self.assertEqual((result.cess, result.total), (D('2000'), D('52000')))     # 4% of 50,000

    def test_rebate_wipes_the_tax_at_the_threshold(self):
        result = annual_tax(D('775000'), RULES)                                    # taxable 700,000: slab tax 20,000 = the maximum rebate
        self.assertEqual((result.slab_tax, result.rebate, result.total), (D('20000'), D('20000'), D('0')))

    def test_marginal_relief_just_above_the_rebate_threshold(self):
        result = annual_tax(D('785000'), RULES)                                    # taxable 710,000: slab tax 21,000 but only 10,000 above the threshold
        self.assertEqual((result.slab_tax, result.rebate), (D('21000'), D('11000')))
        self.assertEqual(result.total, D('10400'))                                 # 10,000 + 4% cess

    def test_without_marginal_relief_the_full_slab_tax_applies_above_the_threshold(self):
        rules = TaxRules(**{**RULES.__dict__, 'rebate_marginal_relief': False})
        self.assertEqual(annual_tax(D('785000'), rules).total, D('21840'))         # 21,000 + 4%

    def test_a_rebate_maximum_below_the_slab_tax_leaves_the_rest(self):
        rules = TaxRules(**{**RULES.__dict__, 'rebate_max': D('12500')})
        self.assertEqual(annual_tax(D('775000'), rules).total, D('7800'))          # (20,000 - 12,500) = 7,500 + 4%

    def test_surcharge_with_marginal_relief_just_over_a_band(self):
        result = annual_tax(D('5085000'), RULES)                                   # taxable 5,010,000; slab tax 1,193,000
        # 10% surcharge would be 119,300, but tax + surcharge may not exceed the 1,190,000 due at 5,000,000 plus the 10,000 extra income
        self.assertEqual((result.slab_tax, result.surcharge), (D('1193000'), D('7000')))
        self.assertEqual(result.total, D('1248000'))                               # (1,193,000 + 7,000) = 1,200,000 + 4% cess 48,000

    def test_surcharge_well_above_the_band_has_no_relief(self):
        result = annual_tax(D('6075000'), RULES)                                   # taxable 6,000,000: slab tax 20,000+30,000+30,000+60,000+1,350,000
        self.assertEqual(result.slab_tax, D('1490000'))
        self.assertEqual(result.surcharge, D('149000'))                            # 10%
        self.assertEqual(result.total, D('1704560'))                               # 1,639,000 + 4% cess 65,560 (my first sum of these two was mis-added)

    def test_no_surcharge_and_no_rebate_configured(self):
        bare = TaxRules(slabs=SLABS, standard_deduction=D('0'), cess_percent=D('0'))
        self.assertEqual(annual_tax(D('1000000'), bare).total, D('50000'))
        self.assertEqual(annual_tax(D('-5'), bare).total, D('0'))                  # a negative income is no income

    def test_the_standard_deduction_cannot_make_income_negative(self):
        self.assertEqual(annual_tax(D('50000'), RULES).taxable_income, D('0'))


class MonthlyTests(SimpleTestCase):
    def test_spreads_what_is_left_over_the_months_left(self):
        self.assertEqual(monthly_tax(D('52000'), D('0'), 12), D('4333'))           # 4,333.33
        self.assertEqual(monthly_tax(D('52000'), D('4333'), 11), D('4333'))        # 47,667 / 11 = 4,333.36

    def test_the_last_month_takes_the_exact_remainder(self):
        deducted = D('0')
        for months_left in range(12, 0, -1):
            deducted += monthly_tax(D('52000'), deducted, months_left)
        self.assertEqual(deducted, D('52000'))

    def test_never_negative_when_too_much_was_deducted(self):
        self.assertEqual(monthly_tax(D('1000'), D('5000'), 3), D('0'))
