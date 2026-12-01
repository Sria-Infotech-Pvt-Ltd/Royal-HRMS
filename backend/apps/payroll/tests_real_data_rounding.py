"""Rounding that matches live payroll (paise kept): the demo seed and the CTC conversion (fictional data)."""
from __future__ import annotations

from django.core.management import call_command
from django.test import TestCase

from apps.payroll.models import PayrollSettings
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure
from apps.payroll.services_ctc_conversion import live_style_specs, rounding_warnings


class SeedRoundingTests(TestCase):
    def setUp(self):
        call_command('seed_payroll_setup_demo', verbosity=0)

    def test_prorated_components_have_no_rounding_and_fixed_ones_keep_theirs(self):
        for component in PayComponent.objects.filter(code__startswith='DEMO_'):
            expected = 'none' if component.depends_on_payment_days else 'round'
            self.assertEqual(component.rounding_mode, expected, component.code)

    def test_net_pay_is_not_rounded_like_live_payroll(self):
        self.assertEqual(PayrollSettings.objects.get().net_pay_rounding, 'none')

    def test_conversion_compares_prorated_rows_without_rounding_and_warns_about_real_slips(self):
        structure = PayStructure.objects.get(code='DEMO-STAFF')
        self.assertEqual(rounding_warnings(structure), [])
        PayComponent.objects.filter(code='DEMO_BASIC').update(rounding_mode='round')
        self.assertEqual(len(rounding_warnings(structure)), 1)
        self.assertTrue(all(spec.rounding_mode == 'none' for spec in live_style_specs(structure) if spec.depends_on_payment_days))
