"""
Fictional data for the browser (end-to-end) tests of the payroll screens. It only runs on a database whose name contains "e2e".

    python manage.py e2e_payroll_data load            # roles, people, components, structure, assignments, settings
    python manage.py e2e_payroll_data reset           # empty the e2e database, then load
    python manage.py e2e_payroll_data clear-payroll   # remove entries, slips and additional salary only (people stay)
    python manage.py e2e_payroll_data query <what> [args]   # print JSON the tests use to check the database

Everyone is fictional (@e2e.example.com). Password for every account: E2eTest#123. April 2026 has 30 days; base 30,000 a month;
BASIC = 50% of base, HRA = 40% of BASIC, SPECIAL = 30% of base, PF = 12% of BASIC up to a 15,000 basic; fixed-26 divisor.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.audit_immutability import allow_purge_in_this_transaction
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.attendance.models import AttendanceRecord
from apps.hrms.models import (DURATION_MORNING, REQ_APPROVED, SEP_APPROVED, Holiday, LeaveRequest, SeparationRequest)
from apps.payroll.models import PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.models_payroll_entry import PayrollEntry
from apps.payroll.models_salary_slip import AdditionalSalary, SalarySlip

PASSWORD = 'E2eTest#123'
DOMAIN = 'e2e.example.com'
BASE = Decimal('30000')
COMPONENTS = (('BASIC', 'earning', 'base * 0.5', True), ('HRA', 'earning', 'BASIC * 0.4', False),
              ('SPECIAL', 'earning', 'base * 0.3', True), ('PF', 'deduction', 'round(min(BASIC, 15000) * 0.12)', False),
              ('BONUS', 'earning', '', False))
ROLES = {                                   # email prefix -> (display name, permissions)
    'admin': ('Payroll Admin', ['payroll.view', 'payroll.edit']),
    'admin2': ('Payroll Admin Two', ['payroll.view', 'payroll.edit']),
    'approver': ('Payroll Approver', ['payroll.view', 'payroll.approve']),
    'approver2': ('Payroll Approver Two', ['payroll.view', 'payroll.approve']),
    'approveronly': ('Approver without view', ['payroll.approve']),
    'hr': ('HR Manager', ['payroll.view']),
    'nopayroll': ('No payroll access', ['attendance.view']),
    'super': ('Company administrator', ['payroll.view', 'payroll.edit', 'payroll.approve']),
    'both': ('Payroll Admin and Approver', ['payroll.view', 'payroll.edit', 'payroll.approve']),
    'taxhr': ('Tax proof reviewer', ['payroll.view', 'tax_declarations.approve']),
}
PEOPLE = {                                  # code -> (name, what is special)
    'E2E001': ('Asha Fictional', 'full month (also the Employee login)'),
    'E2E002': ('Bala Fictional', 'joined 16 April 2026'),
    'E2E003': ('Chitra Fictional', 'last working day 10 April 2026'),
    'E2E004': ('Dev Fictional', '2 days leave without pay (6-7 April)'),
    'E2E005': ('Esha Fictional', 'two half days leave without pay'),
    'E2E006': ('Farid Fictional', 'whole month leave without pay'),
    'E2E007': ('Gita Fictional', 'salary revised on 20 April 2026'),
    'E2E008': ('Hari Fictional', 'for additional salary tests'),
    'E2E009': ('Indu Fictional', 'no salary assignment (fails in a bulk run)'),
}


def d(year, month, day):
    return date(year, month, day)


class Command(BaseCommand):
    help = 'Load, reset or query the fictional data used by the payroll browser tests (e2e database only).'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['load', 'load-tax', 'load-live', 'load-accounting', 'reset', 'clear-payroll', 'query'])
        parser.add_argument('params', nargs='*')

    def handle(self, *, action, **options):
        if 'e2e' not in connection.settings_dict['NAME']:
            raise CommandError(f"Refusing to run on database '{connection.settings_dict['NAME']}': its name must contain 'e2e'.")
        if action == 'reset':
            call_command('flush', interactive=False, verbosity=0)
            call_command('sync_permissions', verbosity=0)
            action = 'load'
        if action == 'load':
            self.load()
            self.stdout.write('e2e data loaded')
        elif action == 'load-tax':
            self.load_tax()
            self.stdout.write('e2e tax data loaded')
        elif action == 'load-live':
            self.load_live()
            self.stdout.write('e2e live payroll data loaded')
        elif action == 'load-accounting':
            self.load_accounting()
            self.stdout.write('e2e accounting data loaded')
        elif action == 'clear-payroll':
            self.clear_payroll()
        else:
            self.stdout.write(json.dumps(self.query(*options['params']), default=str))

    # ── load ────────────────────────────────────────────────────────────
    def load(self):
        settings, _ = PayrollSettings.objects.get_or_create()
        settings.payroll_based_on, settings.payment_days_divisor = 'leave', PayrollSettings.DIVISOR_FIXED_26
        settings.net_pay_rounding, settings.include_holidays_in_total_working_days = PayrollSettings.ROUND_NONE, False
        settings.save()
        Holiday.objects.all().delete()
        self.load_components()
        self.load_generic_bank_template()
        self.load_logins()
        self.load_people()

    def load_components(self):
        for order, (code, category, formula, prorated) in enumerate(COMPONENTS, start=1):
            PayComponent.objects.get_or_create(code=code, defaults=dict(
                name=code.title(), category=category, calculation_method='formula' if formula else 'fixed', formula=formula,
                depends_on_payment_days=prorated, rounding_mode='none', display_order=order, status='published'))
        structure, created = PayStructure.objects.get_or_create(code='E2E-STD', defaults={'name': 'E2E standard', 'status': 'published'})
        if created:
            for order, code in enumerate(('BASIC', 'HRA', 'SPECIAL', 'PF')):
                PayStructureComponent.objects.create(structure=structure, component_code=code, order=order)

    def load_generic_bank_template(self):
        """The generic NEFT-style template normally comes from a migration; `flush` removes it, so the e2e data puts it back."""
        from apps.payroll.models_accounting import SlipBankTemplate
        SlipBankTemplate.objects.get_or_create(code='GENERIC-NEFT', defaults={
            'name': 'Generic NEFT (CSV)', 'date_format': '%d-%m-%Y', 'file_type': 'csv', 'include_header': True, 'file_name_pattern': 'neft_salary_{period}_v{version}.csv',
            'columns': [{'header': 'Sr No', 'source': 'serial'}, {'header': 'Beneficiary Name', 'source': 'employee_name'},
                        {'header': 'Beneficiary Account Number', 'source': 'account_number'}, {'header': 'IFSC', 'source': 'ifsc'},
                        {'header': 'Amount', 'source': 'amount'}, {'header': 'Payment Date', 'source': 'pay_date'}, {'header': 'Narration', 'source': 'narration'}]})

    def load_logins(self):
        for prefix, (title, permissions) in ROLES.items():
            if not User.objects.filter(email=f'e2e-{prefix}@{DOMAIN}').exists():
                make_user(f'e2e-{prefix}@{DOMAIN}', role=make_role(f'e2e_{prefix}', title, permissions), password=PASSWORD,
                          full_name=f'{title} Fictional', employee_id='', date_of_joining=d(2020, 1, 1), must_change_password=False,
                          is_superuser=prefix == 'super')

    def assign(self, employee, base, from_date, structure):
        return EmployeeCompensation.objects.create(
            employee=employee, pay_structure=structure, annual_ctc=base * 12, base=base, effective_from=from_date,
            status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now())

    def load_people(self):
        structure = PayStructure.objects.get(code='E2E-STD')
        people = {}
        for code, (name, _note) in PEOPLE.items():
            email = f'e2e-employee@{DOMAIN}' if code == 'E2E001' else f'e2e-{code.lower()}@{DOMAIN}'
            if User.objects.filter(email=email).exists():
                people[code] = User.objects.get(email=email)
                continue
            joined = d(2026, 4, 16) if code == 'E2E002' else d(2025, 1, 1)
            people[code] = make_user(email, password=PASSWORD, full_name=name, employee_id=code, branch='Hyderabad', date_of_joining=joined, must_change_password=False)
            if code != 'E2E009':
                self.assign(people[code], BASE, d(2026, 1, 1) if code != 'E2E002' else joined, structure)
        self.assign(people['E2E007'], Decimal('36000'), d(2026, 4, 20), structure) if not EmployeeCompensation.objects.filter(
            employee=people['E2E007'], base=Decimal('36000')).exists() else None
        self.load_absences(people)

    def load_absences(self, people):
        if LeaveRequest.objects.filter(employee=people['E2E004']).exists():
            return
        kind = SeparationRequest._meta.get_field('separation_type').choices[0][0]
        SeparationRequest.objects.create(employee=people['E2E003'], separation_type=kind, request_date=d(2026, 3, 1),
                                         proposed_last_working_day=d(2026, 4, 10), status=SEP_APPROVED)
        LeaveRequest.objects.create(employee=people['E2E004'], leave_type='LWP', start_date=d(2026, 4, 6), end_date=d(2026, 4, 7),
                                    total_days=Decimal('2'), status=REQ_APPROVED, is_lwp=True)
        for day in (6, 7):
            LeaveRequest.objects.create(employee=people['E2E005'], leave_type='LWP', start_date=d(2026, 4, day), end_date=d(2026, 4, day),
                                        total_days=Decimal('0.5'), duration=DURATION_MORNING, status=REQ_APPROVED, is_lwp=True)
        LeaveRequest.objects.create(employee=people['E2E006'], leave_type='LWP', start_date=d(2026, 4, 1), end_date=d(2026, 4, 30),
                                    total_days=Decimal('30'), status=REQ_APPROVED, is_lwp=True)

    # ── income tax (Phase 4) ─────────────────────────────────────────────
    def load_tax(self):
        """Fictional slabs (verify with a CA before any real use), a window, a structure with an income tax component and three people:
        E2E010 (new regime, 100,000 a month, the 'taxemp' login), E2E011 (old regime, declares 150,000 under 80C) and E2E012 (joined 1 Oct 2026)."""
        from apps.payroll.models import EmployeeTaxDeclaration, TaxProofSubmission, TaxSection
        from apps.payroll.models_tax_declaration import TaxDeclarationWindow
        from apps.payroll.models_tax_year import TaxRegime, TaxYearConfig
        charges = [{'name': 'Health and education cess', 'percent_of_tax': '4'}]
        new = [('0', '300000', '0'), ('300000', '700000', '0.05'), ('700000', '1000000', '0.10'), ('1000000', '1200000', '0.15'),
               ('1200000', '1500000', '0.20'), ('1500000', None, '0.30')]
        old = [('0', '250000', '0'), ('250000', '500000', '0.05'), ('500000', '1000000', '0.20'), ('1000000', None, '0.30')]
        rows = lambda slabs: [{'start': a, 'end': b, 'rate': r, 'condition': ''} for a, b, r in slabs]
        for code, name, slabs, std, rebate, rebate_max in (('new', 'E2E new regime (fictional)', new, '75000', '700000', '20000'),
                                                           ('old', 'E2E old regime (fictional)', old, '50000', '0', None)):
            regime, _ = TaxRegime.objects.get_or_create(code=code)
            TaxYearConfig.objects.get_or_create(regime=regime, financial_year_start=2026, defaults=dict(
                name=name, slabs=rows(slabs), standard_deduction=Decimal(std), rebate_threshold=Decimal(rebate),
                rebate_max=Decimal(rebate_max) if rebate_max else None, cess_rate=Decimal('0.04'), other_charges=charges,
                surcharge_bands=[{'from': '5000000', 'rate': '0.10'}], source_citation='FICTIONAL - verify with a chartered accountant'))
        TaxSection.objects.get_or_create(code='80C', defaults={'name': 'Fictional savings section', 'applicable_regime_codes': ['old'], 'cap_amount': Decimal('150000')})
        TaxSection.objects.get_or_create(code='80D', defaults={'name': 'Fictional health section', 'applicable_regime_codes': ['old'], 'cap_amount': Decimal('25000')})
        TaxDeclarationWindow.objects.get_or_create(financial_year_start=2026, legal_entity=None, defaults=dict(
            declaration_open_from=d(2026, 4, 1), declaration_open_to=d(2026, 6, 30), proof_open_from=d(2026, 12, 1), proof_open_to=d(2027, 1, 31)))
        PayComponent.objects.get_or_create(code='SAL', defaults=dict(name='Salary', category='earning', calculation_method='formula', formula='base',
                                                                    depends_on_payment_days=False, rounding_mode='none', status='published'))
        PayComponent.objects.get_or_create(code='TDS', defaults=dict(name='Income tax', category='deduction', calculation_method='fixed', is_taxable=False,
                                                                    variable_based_on_taxable_salary=True, rounding_mode='none', status='published'))
        structure, created = PayStructure.objects.get_or_create(code='E2E-TAX', defaults={'name': 'E2E with income tax', 'status': 'published'})
        if created:
            for order, code in enumerate(('SAL', 'TDS')):
                PayStructureComponent.objects.create(structure=structure, component_code=code, order=order)
        for code, email, name in (('E2E010', f'e2e-taxemp@{DOMAIN}', 'Jaya Fictional'), ('E2E011', f'e2e-e2e011@{DOMAIN}', 'Kiran Fictional'),
                                  ('E2E012', f'e2e-e2e012@{DOMAIN}', 'Lata Fictional')):
            if User.objects.filter(email=email).exists():
                continue
            joined = d(2026, 10, 1) if code == 'E2E012' else d(2025, 1, 1)
            person = make_user(email, password=PASSWORD, full_name=name, employee_id=code, branch='Hyderabad', must_change_password=False, date_of_joining=joined)
            self.assign(person, Decimal('100000'), d(2026, 10, 1) if code == 'E2E012' else d(2026, 1, 1), structure)
            if code == 'E2E011':
                declaration = EmployeeTaxDeclaration.objects.create(employee=person, financial_year_start=2026, tax_regime='old',
                                                                    declared_investments={'80C': 150000})
                TaxProofSubmission.objects.create(declaration=declaration, section_code='80C', declared_amount=Decimal('150000'))

    # ── live payroll cycle and CTC data (for the Shadow comparison and CTC conversion screens) ──────────
    def load_live(self):
        """A live April 2026 cycle with payslips (read only by the new engine) and two people with only a CTC record (not yet on the new engine).
        E2E001 agrees with the new engine; E2E004's live PF is deliberately wrong; E2E010's live income tax is the flat estimate (5,000)."""
        from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig, PayrollCycle
        self.load_tax()
        settings = PayrollSettings.objects.get_or_create()[0]
        settings.shadow_component_map = {'basic': 'BASIC', 'hra': 'HRA', 'special_allowance': 'SPECIAL', 'pf_employee': 'PF', 'income_tax': 'TDS',
                                         'esi_employee': '', 'pt_deduction': '', 'lwf_employee': ''}
        settings.save()
        admin = User.objects.get(email=f'e2e-admin@{DOMAIN}')
        cycle, created = PayrollCycle.objects.get_or_create(cycle_start=d(2026, 4, 1), cycle_end=d(2026, 4, 30),
                                                            defaults={'pay_date': d(2026, 4, 30), 'created_by': admin})
        if created:
            rows = {'E2E001': dict(basic='15000', hra='6000', special_allowance='9000', pf_employee='1800', gross_earnings='30000', income_tax='0',
                                   total_deductions='1800', net_pay='28200'),
                    'E2E004': dict(basic='13846.15', hra='5538.46', special_allowance='8307.69', pf_employee='1800', gross_earnings='27692.30', income_tax='0',
                                   total_deductions='1800', net_pay='25892.30'),
                    'E2E010': dict(basic='0', hra='0', special_allowance='0', pf_employee='0', gross_earnings='100000', income_tax='5000',
                                   total_deductions='5000', net_pay='95000')}
            for code, values in rows.items():
                EmployeePayslip.objects.create(cycle=cycle, employee=User.objects.get(employee_id=code), annual_ctc=Decimal('360000'),
                                               monthly_ctc=Decimal('30000'), **{key: Decimal(value) for key, value in values.items()})
        for code, name in (('E2E020', 'Mala Fictional'), ('E2E021', 'Nikhil Fictional')):
            email = f'e2e-{code.lower()}@{DOMAIN}'
            if not User.objects.filter(email=email).exists():
                person = make_user(email, password=PASSWORD, full_name=name, employee_id=code, branch='Hyderabad', must_change_password=False,
                                   date_of_joining=d(2025, 1, 1))
                EmployeeSalaryConfig.objects.create(employee=person, annual_ctc=Decimal('480000'), effective_from=d(2026, 1, 1))

    # ── accounting and bank file data ───────────────────────────────────────
    def load_accounting(self):
        """Three people in the department 'E2E-ACCT' (so an entry can be limited to them): E2E001 (full month), E2E004 (2 days leave without pay) and
        E2E008 (full month, NO bank details). E2E001 and E2E004 get fictional bank details. Net pay: 28,200.00 + 26,030.30 + 28,200.00."""
        from apps.accounts.models import EmployeeProfile
        for code in ('E2E001', 'E2E004', 'E2E008'):
            User.objects.filter(employee_id=code).update(department='E2E-ACCT')
        for code, number in (('E2E001', '111122223333'), ('E2E004', '444455556666')):
            person = User.objects.get(employee_id=code)
            EmployeeProfile.objects.update_or_create(user=person, defaults={'account_number': number, 'ifsc_code': 'FAKE0001234', 'bank_name': 'Fictional Bank',
                                                                            'account_holder_name': person.full_name})

    # ── clear / query ────────────────────────────────────────────────────
    def clear_payroll(self):
        from apps.payroll.models_accounting import PayrollJournal, SlipBankFile
        SlipBankFile.objects.all().delete()
        PayrollJournal.objects.filter(reversal_of__isnull=False).delete()
        PayrollJournal.objects.all().delete()
        PayrollEntry.objects.all().delete()                      # the rows go with it (cascade); slips below
        SalarySlip.objects.all().delete()
        AdditionalSalary.objects.all().delete()
        with transaction.atomic():
            allow_purge_in_this_transaction()  # the audit table is append-only; this throwaway e2e data is cleared on purpose
            AuditLog.objects.filter(module='payroll').delete()
        self.stdout.write('payroll entries, slips and additional salary cleared')

    def query(self, what, *args):
        if what == 'slip':                                       # slip <employee code> <period start>
            slip = SalarySlip.objects.filter(employee__employee_id=args[0], period_start=args[1]).exclude(status='cancelled').first()
            if slip is None:
                return None
            lines = {line.component_code: str(line.amount) for line in slip.lines.all()}
            return {'status': slip.status, 'payment_days': str(slip.payment_days), 'total_working_days': str(slip.total_working_days),
                    'gross': str(slip.gross_pay), 'deductions': str(slip.total_deduction), 'net': str(slip.net_pay), 'lines': lines,
                    'is_shadow': slip.is_shadow, 'id': str(slip.pk)}
        if what == 'slip_count':
            return SalarySlip.objects.exclude(status='cancelled').count()
        if what == 'entry':                                      # entry <period start>
            entry = PayrollEntry.objects.filter(period_start=args[0]).order_by('-created_at').first()
            if entry is None:
                return None
            return {'id': str(entry.pk), 'status': entry.status, 'total': entry.total_employees, 'created': entry.created_count,
                    'failed': entry.failed_count, 'prepared_by': entry.prepared_by.email if entry.prepared_by else '',
                    'submitted_by': entry.submitted_by.email if entry.submitted_by else '', 'cancel_reason': entry.cancel_reason}
        if what == 'entry_count':
            return PayrollEntry.objects.count()
        if what == 'audit':                                      # audit <action>
            return [{'user': log.user.email if log.user else '', 'changes': log.changes}
                    for log in AuditLog.objects.filter(action=args[0]).order_by('created_at')]
        if what == 'structure':                                  # structure <code>  (every version, newest last)
            return [{'code': s.code, 'status': s.status, 'version': s.version, 'frequency': s.payroll_frequency, 'name': s.name,
                     'rows': [r.component_code for r in s.structure_components.order_by('order')]}
                    for s in PayStructure.objects.filter(code__startswith=args[0]).order_by('version', 'code')]
        if what == 'assignments':                                # assignments <employee code>
            return [{'base': str(a.base), 'status': a.status, 'from': str(a.effective_from), 'structure': a.pay_structure.code if a.pay_structure else ''}
                    for a in EmployeeCompensation.objects.filter(employee__employee_id=args[0]).order_by('effective_from')]
        if what == 'period':                                     # period <name>
            from apps.payroll.models_payroll_period import PayrollPeriod
            return [{'name': p.name, 'start': str(p.start_date), 'end': str(p.end_date), 'active': p.is_active}
                    for p in PayrollPeriod.objects.filter(name=args[0])]
        if what == 'slab':                                       # slab <name>
            from apps.payroll.models_tax_year import TaxYearConfig
            return [{'name': c.name, 'regime': c.regime.code, 'fy': c.financial_year_start, 'standard': str(c.standard_deduction),
                     'rows': len(c.slabs)} for c in TaxYearConfig.objects.filter(name=args[0])]
        if what == 'additional':                                 # additional <employee code>
            return [{'component': a.component.code, 'amount': str(a.amount), 'status': a.status, 'overwrite': a.overwrite_existing,
                     'date': str(a.payroll_date)} for a in AdditionalSalary.objects.filter(employee__employee_id=args[0]).order_by('created_at')]
        if what == 'proof':                                      # proof <employee code>
            from apps.payroll.models import TaxProofSubmission
            return [{'section': p.section_code, 'declared': str(p.declared_amount), 'approved': None if p.approved_amount is None else str(p.approved_amount),
                     'status': p.status, 'remarks': p.remarks} for p in TaxProofSubmission.objects.filter(declaration__employee__employee_id=args[0])]
        if what == 'previous_income':                            # previous_income <employee code>
            from apps.payroll.models_tax_previous import PreviousEmployerIncome
            return [{'fy': r.financial_year_start, 'income': str(r.income), 'tax': str(r.tax_deducted)}
                    for r in PreviousEmployerIncome.objects.filter(employee__employee_id=args[0])]
        if what == 'window':
            from apps.payroll.models_tax_declaration import TaxDeclarationWindow
            return [{'fy': w.financial_year_start, 'lock': str(w.regime_lock_date), 'proof_to': str(w.proof_open_to)} for w in TaxDeclarationWindow.objects.all()]
        if what == 'slab_full':                                  # slab_full <name>
            from apps.payroll.models_tax_year import TaxYearConfig
            return [{'rebate_threshold': str(c.rebate_threshold), 'rebate_max': None if c.rebate_max is None else str(c.rebate_max),
                     'surcharge': c.surcharge_bands, 'rebate_relief': c.rebate_marginal_relief} for c in TaxYearConfig.objects.filter(name=args[0])]
        if what == 'opening':                                    # opening <financial year>
            from apps.payroll.models_opening_balance import OpeningBalanceBatch
            return [{'id': str(b.pk), 'status': b.status, 'rows': b.row_count, 'source': b.source, 'cutover': str(b.cutover_month),
                     'errors': len(b.validation.get('errors', [])), 'warnings': len(b.validation.get('warnings', [])),
                     'prepared_by': b.prepared_by.email if b.prepared_by else '', 'approved_by': b.approved_by.email if b.approved_by else ''}
                    for b in OpeningBalanceBatch.objects.filter(financial_year_start=int(args[0])).order_by('created_at')]
        if what == 'regime':                                     # regime <employee code> <financial year>
            from apps.payroll.models import EmployeeTaxDeclaration
            row = EmployeeTaxDeclaration.objects.filter(employee__employee_id=args[0], financial_year_start=int(args[1])).first()
            return row.tax_regime if row else None
        if what == 'slab_rows':                                  # slab_rows <name>
            from apps.payroll.models_tax_year import TaxYearConfig
            config = TaxYearConfig.objects.filter(name=args[0]).first()
            return None if config is None else {'slabs': config.slabs, 'std': str(config.standard_deduction), 'regime': config.regime.code, 'fy': config.financial_year_start}
        if what == 'opening_rows':                               # opening_rows <batch id>
            from apps.payroll.models_opening_balance import OpeningBalance
            return {row.employee.employee_id: {'taxable': str(row.taxable_earnings), 'tds': str(row.tds_deducted)}
                    for row in OpeningBalance.objects.filter(batch_id=args[0]).select_related('employee')}
        if what == 'live_payslip':                               # live_payslip <employee code>
            from apps.payroll.models import EmployeePayslip
            row = EmployeePayslip.objects.filter(employee__employee_id=args[0]).first()
            return None if row is None else {'income_tax': str(row.income_tax), 'pf': str(row.pf_employee), 'net': str(row.net_pay)}
        if what == 'journals':                                   # journals <entry period start>
            from apps.payroll.models_accounting import PayrollJournal
            entry = PayrollEntry.objects.filter(period_start=args[0]).exclude(status='cancelled').order_by('-created_at').first() or PayrollEntry.objects.filter(period_start=args[0]).order_by('-created_at').first()
            if entry is None:
                return []
            return [{'id': str(j.pk), 'kind': j.kind, 'status': j.status, 'debit': str(j.total_debit), 'credit': str(j.total_credit), 'reason': j.reason,
                     'lines': {f'{l.account_code}|{l.cost_centre}': [str(l.debit), str(l.credit)] for l in j.lines.all()}}
                    for j in PayrollJournal.objects.filter(entry=entry).order_by('created_at')]
        if what == 'bank_files':                                 # bank_files <entry period start>
            from apps.payroll.models_accounting import SlipBankFile
            return [{'version': f.version, 'rows': f.row_count, 'total': str(f.total_amount), 'excluded': f.excluded, 'reason': f.reason, 'by': f.generated_by.email if f.generated_by else ''}
                    for f in SlipBankFile.objects.filter(entry__period_start=args[0]).order_by('created_at')]
        if what == 'audit_text':                                 # audit_text <action prefix>  (all changes as one string, to check what is NOT in it)
            return ' '.join(str(log.changes) for log in AuditLog.objects.filter(action__startswith=args[0]))
        if what == 'gl':
            from apps.payroll.models import GLMapping
            return {m.component_code: [m.debit_account_code, m.credit_account_code] for m in GLMapping.objects.all()}
        if what == 'setting':
            return str(getattr(PayrollSettings.objects.get(), args[0]))
        if what == 'component':
            component = PayComponent.objects.filter(code=args[0]).first()
            return None if component is None else {'name': component.name, 'formula': component.formula, 'status': component.status,
                                                   'category': component.category}
        raise CommandError(f'Unknown query: {what}')
