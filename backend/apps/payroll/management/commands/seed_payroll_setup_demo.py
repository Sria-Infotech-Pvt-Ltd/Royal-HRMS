"""
Demo data for Payroll setup (new engine): sample components, one submitted structure, one income tax slab and one payroll
period. Fictional numbers only; safe to run more than once (existing rows are left as they are).

    python manage.py seed_payroll_setup_demo
"""
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.payroll.models import PayrollSettings
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.models_payroll_period import PayrollPeriod
from apps.payroll.models_tax_year import TaxRegime, TaxYearConfig
from apps.payroll.services_salary_masters import check_structure

EARN, DED = PayComponent.CATEGORY_EARNING, PayComponent.CATEGORY_DEDUCTION
FORMULA, FIXED = PayComponent.METHOD_FORMULA, PayComponent.METHOD_FIXED

# (abbreviation, name, type, method, formula, condition, fixed amount, prorated, taxable, is income tax)
COMPONENTS = [
    ('DEMO_BASIC', 'Basic (demo)', EARN, FORMULA, 'base * 0.5', '', None, True, True, False),
    ('DEMO_HRA', 'House rent allowance (demo)', EARN, FORMULA, 'DEMO_BASIC * 0.4', '', None, False, True, False),
    ('DEMO_SPECIAL', 'Special allowance (demo)', EARN, FORMULA, 'base * 0.3', '', None, True, True, False),
    ('DEMO_BONUS', 'Bonus (demo)', EARN, FIXED, '', '', Decimal('0'), False, True, False),
    ('DEMO_PF', 'Provident fund (demo)', DED, FORMULA, 'round(min(DEMO_BASIC, 15000) * 0.12)', '', None, False, False, False),
    ('DEMO_PT', 'Professional tax (demo)', DED, FORMULA, '200 if base > 20000 else 0', '', None, False, False, False),
    ('DEMO_TDS', 'Income tax (demo)', DED, FORMULA, '', '', None, False, False, True),
]


class Command(BaseCommand):
    help = 'Create demo salary components, a submitted structure, an income tax slab and a payroll period (fictional data).'

    @transaction.atomic
    def handle(self, *args, **options):
        for order, (code, name, kind, method, formula, condition, amount, prorated, taxable, is_tax) in enumerate(COMPONENTS, start=1):
            PayComponent.objects.get_or_create(code=code, defaults=dict(
                name=name, category=kind, calculation_method=method, formula=formula, condition=condition, default_value=amount,
                depends_on_payment_days=prorated, is_taxable=taxable, variable_based_on_taxable_salary=is_tax,
                display_order=order, status=PayComponent.STATUS_PUBLISHED,
                # Live payroll keeps paise (13846.15). A prorated amount must not be rounded to the whole rupee or the two sides
                # differ by up to a rupee per component, so prorated components start with "No rounding".
                rounding_mode='none' if prorated else 'round',
            ))
        settings, _ = PayrollSettings.objects.get_or_create()
        if settings.net_pay_rounding != PayrollSettings.ROUND_NONE:     # live payroll stores net pay as calculated (paise), not rounded
            settings.net_pay_rounding = PayrollSettings.ROUND_NONE
            settings.save(update_fields=['net_pay_rounding', 'updated_at'])
        structure, created = PayStructure.objects.get_or_create(code='DEMO-STAFF', defaults={'name': 'Staff (demo)'})
        if created:
            for order, row in enumerate(COMPONENTS, start=1):
                PayStructureComponent.objects.create(structure=structure, component_code=row[0], order=order)
            problems = check_structure(structure)
            if problems:
                raise RuntimeError('; '.join(problems))
            structure.status = PayStructure.STATUS_PUBLISHED
            structure.save(update_fields=['status', 'updated_at'])
        regime, _ = TaxRegime.objects.get_or_create(code=TaxRegime.CODE_NEW)
        TaxYearConfig.objects.get_or_create(regime=regime, financial_year_start=2099, defaults=dict(
            name='Demo slab (fictional)', source_citation='FICTIONAL demo figures - verify with a chartered accountant before any real use',
            rebate_threshold=Decimal('0'), surcharge_bands=[{'from': '5000000', 'rate': '0.10'}], standard_deduction=Decimal('50000'), cess_rate=Decimal('0.04'),
            other_charges=[{'name': 'Cess (demo)', 'percent_of_tax': '4'}],
            slabs=[{'start': '0', 'end': '300000', 'rate': '0', 'condition': ''},
                   {'start': '300000', 'end': '900000', 'rate': '0.1', 'condition': ''},
                   {'start': '900000', 'end': None, 'rate': '0.2', 'condition': ''}],
        ))
        PayrollPeriod.objects.get_or_create(start_date=date(2099, 4, 1), end_date=date(2100, 3, 31), legal_entity=None,
                                            defaults={'name': 'Demo period FY 2099-00'})
        self.stdout.write(self.style.SUCCESS('Payroll setup demo data is in place (codes start with DEMO).'))
