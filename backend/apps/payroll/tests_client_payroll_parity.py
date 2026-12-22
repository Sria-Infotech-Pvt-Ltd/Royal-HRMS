"""
Client payroll parity — Internal (fixed 30-day month) and IT Team (fixed working
days) methods, compared with what the EXISTING payroll engine produces.

Nothing here changes the engine. Every test builds its own data in the test
database (branches, statutory settings, salary components, attendance, leave,
holidays, adjustments), runs the real process_payroll_cycle(), and compares the
payslip with the client's spreadsheet formulas:

  IT Team   earned component = ROUNDUP(component / 25 x paid days)
            PF 12% / 13%     = ROUNDUP(earned Basic x rate)
            PT               = 200 when earned gross > 12,000
            Final Payable    = Net Pay - earned Performance Allowance
            CTC              = earned gross + employer PF
  Internal  earned component = ROUND(component x paid days / 30)
            PT               = 200 when earned gross >= 12,000
            CTC (sheet)      = earned gross

Each comparison is recorded with a category:
  Match | Rounding difference | Calculation defect | Missing functionality |
  Configuration difference | Client Excel inconsistency | Attendance data
and the tests assert the category, so a later engine change that closes (or
opens) a gap shows up here.

Salary figures in this file are invented grades, not client data. The real
workbooks are compared only when their paths are given (never committed):
  PAYROLL_PARITY_IT_XLSX        IT Team wage register workbook
  PAYROLL_PARITY_INTERNAL_XLSX  salary-slip workbook (INTERNAL sheet)
  PAYROLL_PARITY_REPORT_DIR     folder for the CSV reports (optional)
Employees are created as IT-01 / INT-01 ...; names are only used in memory to
join the attendance sheet to the register, and never stored or reported.
"""
from __future__ import annotations

import csv
import datetime
import io
import os
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from unittest import skipUnless

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.accounts.factories import make_user
from apps.accounts.models import EmployeeProfile
from apps.branch.models import Branch, City
from apps.payroll.models import (
    BranchPayrollConfig, EmployeePayslip, EmployeeSalaryConfig, PayrollAdjustment, PayrollCycle, PayrollSettings,
    SalaryTransferItem, StatutoryConfig,
)
from apps.payroll import tests_salary_components as _existing   # module, so its TestCases aren't re-collected here
from apps.payroll.tests_salary_components import FIXED, SalaryFixtureMixin, _row
from apps.payroll.views.cycles import (
    PRORATION_LABEL, component_gross, payslip_amount_payable, payslip_component_wise, process_payroll_cycle,
)

D = Decimal
ZERO, ONE, CENT = D('0'), D('1'), D('0.01')
date = datetime.date

MATCH = 'Match'
ROUNDING = 'Rounding difference'
DEFECT = 'Calculation defect'
MISSING = 'Missing functionality'
CONFIG = 'Configuration difference'
EXCEL = 'Client Excel inconsistency'
DATA = 'Attendance data'

NOV = (date(2026, 11, 1), date(2026, 11, 30))     # Sundays 1, 8, 15, 22, 29 -> 25 working days
SEP = (date(2026, 9, 1), date(2026, 9, 30))       # Sundays 6, 13, 20, 27 -> 26 working days
OCT = (date(2026, 10, 1), date(2026, 10, 31))

# Invented grades with the client's component layout.
IT_GRADE = {'Basic': D('14000'), 'HRA': D('8000'), 'Performance Allowance': D('3500'),
            'Bonus': (D('14000') * D('8.33') / 100).quantize(ONE, ROUND_CEILING)}          # ROUNDUP -> 1167
INT_GRADE_A = {'Basic': D('15000'), 'HRA': D('9000'), 'Bonus': D('1250'), 'Other Allowance': D('4750')}   # 30,000
INT_GRADE_B = {'Basic': D('11000'), 'HRA': D('2500'), 'Bonus': D('917'), 'Other Allowance': D('583')}     # 15,000

REPORT: list[dict] = []


# ─── The client's spreadsheet formulas ────────────────────────────────────────

def roundup(x) -> Decimal:
    """Excel ROUNDUP(x, 0) for the non-negative amounts used here."""
    return D(x).quantize(ONE, ROUND_CEILING)


def round_half(x) -> Decimal:
    """Excel ROUND(x, 0)."""
    return D(x).quantize(ONE, ROUND_HALF_UP)


def excel_it(comps: dict, paid, days=25, pf=True, advance=ZERO) -> dict:
    paid, advance = D(str(paid)), D(str(advance))
    earned = {k: roundup(v / days * paid) for k, v in comps.items()}
    gross = sum(earned.values(), ZERO)
    pf_ee = roundup(earned['Basic'] * D('0.12')) if pf else ZERO
    pf_er = roundup(earned['Basic'] * D('0.13')) if pf else ZERO
    pt = D('200') if gross > 12000 else ZERO
    deductions = pf_ee + pt + advance
    net = gross - deductions
    return {**{f'Earned {k}': v for k, v in earned.items()},
            'Earned Gross': gross, 'PF Employee': pf_ee, 'PF Employer': pf_er, 'ESIC Employee': ZERO,
            'Professional Tax': pt, 'Advance / Deductions': advance, 'Total Deductions (excl. LOP)': deductions,
            'Net Pay': net, 'Final Payable': net - earned.get('Performance Allowance', ZERO),
            'Earned CTC': gross + pf_er}


def excel_internal(comps: dict, paid, additions=ZERO, advance=ZERO, days=30) -> dict:
    paid, additions, advance = D(str(paid)), D(str(additions)), D(str(advance))
    earned = {k: round_half(v * paid / days) for k, v in comps.items()}
    gross = sum(earned.values(), ZERO) + additions
    pt = D('200') if gross >= 12000 else ZERO
    deductions = pt + advance
    return {**{f'Earned {k}': v for k, v in earned.items()},
            'Additions (arrear / extra work / travel / reimbursement)': additions,
            'Earned Gross': gross, 'PF Employee': ZERO, 'ESIC Employee': ZERO, 'Professional Tax': pt,
            'Advance / Deductions': advance, 'Total Deductions (excl. LOP)': deductions,
            'Net Pay': gross - deductions, 'Final Payable': gross - deductions, 'Earned CTC': gross}


# ─── What the engine produced, in the same terms ──────────────────────────────

def engine_view(p: EmployeePayslip, transfer_amount=None) -> dict:
    not_employed = D(str((p.other_deductions or {}).get(PRORATION_LABEL, 0)))
    additions = p.reimbursements + p.bonus + p.adjustments_earning
    if payslip_component_wise(p):
        # Phase 2, component-wise earned salary: the saved earned amount of every component.
        earned = {r['name']: D(r['earned']) for r in p.earned_components}
        return {
            **{f'Earned {k}': v for k, v in earned.items()},
            'Additions (arrear / extra work / travel / reimbursement)': additions,
            'Earned Gross': p.earned_gross + additions,
            'PF Employee': p.pf_employee, 'PF Employer': p.pf_employer, 'ESIC Employee': p.esi_employee,
            'Professional Tax': p.pt_deduction, 'Advance / Deductions': p.adjustments_deduction,
            'Total Deductions (excl. LOP)': p.total_deductions - p.lop_deduction - not_employed,
            'Net Pay': p.net_pay,
            'Final Payable': payslip_amount_payable(p) if transfer_amount is None else transfer_amount,
            'Earned CTC': p.earned_ctc,
        }
    prorated = p.lop_deduction > 0 or not_employed > 0
    lines = {'Basic': p.basic, 'HRA': p.hra, **{k: D(str(v)) for k, v in (p.other_earnings or {}).items()}}
    if p.special_allowance:
        lines['Special Allowance'] = p.special_allowance
    return {
        # The engine keeps every component at its full monthly amount and deducts LOP /
        # not-employed days as single lines: no component-wise earned amounts exist.
        **{f'Earned {k}': (None if prorated else v) for k, v in lines.items()},
        'Additions (arrear / extra work / travel / reimbursement)': additions,
        'Earned Gross': component_gross(p) - p.lop_deduction - not_employed + additions,
        'PF Employee': p.pf_employee, 'PF Employer': p.pf_employer, 'ESIC Employee': p.esi_employee,
        'Professional Tax': p.pt_deduction, 'Advance / Deductions': p.adjustments_deduction,
        'Total Deductions (excl. LOP)': p.total_deductions - p.lop_deduction - not_employed,
        'Net Pay': p.net_pay,
        'Final Payable': p.net_pay if transfer_amount is None else transfer_amount,
        'Earned CTC': None,
    }


_STRUCTURAL = {
    'Final Payable': 'No Performance Allowance withholding / separate Final Payable: the bank transfer pays Net Pay',
    'Earned CTC': 'Earned CTC is not calculated per payslip (only the configured annual / monthly CTC is stored)',
}


def compare(group, ref, scenario, expected: dict, actual: dict, overrides=None) -> dict:
    """Record one row per expected component; returns {component: (category, diff)}.

    overrides: {component or '*': (category, reason)} for value differences whose
    cause is known from the scenario (configuration, Excel, attendance data)."""
    overrides = overrides or {}
    out, upstream = {}, []
    for comp, exp in expected.items():
        if exp is None:
            continue
        act = actual.get(comp, ZERO)
        exp = D(str(exp)).quantize(CENT)
        if act is None:
            diff, cat = None, MISSING
            reason = _STRUCTURAL.get(comp, 'Component-wise earned amounts are not calculated: LOP / proration is one '
                                           'deduction from total gross, components stay at the full monthly amount')
        else:
            act = D(str(act)).quantize(CENT)
            diff = act - exp
            cat, reason = MATCH, ''
            if diff:
                internal_payable = group == 'Internal' and comp == 'Final Payable'      # Internal: payable = net
                if (comp in _STRUCTURAL and comp not in overrides and not internal_payable
                        and not (comp == 'Earned CTC' and upstream)):
                    cat, reason = MISSING, _STRUCTURAL[comp]
                elif comp in overrides or '*' in overrides:
                    cat, reason = overrides.get(comp) or overrides['*']
                elif comp in ('PF Employee', 'PF Employer'):
                    cat, reason = DEFECT, ('PF is calculated on the full monthly Basic, not the earned Basic after '
                                           'LOP / proration (confirm the statutory rule before changing)')
                elif (comp in ('Net Pay', 'Total Deductions (excl. LOP)', 'Earned CTC') or internal_payable) and upstream:
                    cat = next((c for c, _ in upstream if c != ROUNDING), ROUNDING)
                    reason = 'Follows: ' + '; '.join(sorted({r for _, r in upstream}))
                elif abs(diff) <= 4:
                    cat, reason = ROUNDING, ('Engine keeps paise and deducts LOP from total gross; Excel rounds '
                                             'each earned component to the rupee')
                else:
                    cat, reason = DEFECT, 'Unexplained difference'
                if comp not in ('Net Pay', 'Total Deductions (excl. LOP)', 'Final Payable', 'Earned CTC'):
                    upstream.append((cat, f'{comp} ({cat.lower()})'))
        REPORT.append({'Group': group, 'Employee reference': ref, 'Scenario': scenario, 'Salary component': comp,
                       'Expected Excel amount': exp, 'Actual Royal HRMS amount': 'Not calculated' if act is None else act,
                       'Difference': '' if diff is None else diff, 'Result': 'Pass' if cat == MATCH else 'Fail',
                       'Category': cat, 'Reason for mismatch': reason})
        out[comp] = (cat, diff)
    return out


def note(group, ref, component, category, reason, expected='', actual=''):
    """A report row that is not an amount comparison (configuration applied, Excel cross-check)."""
    diff = (actual - expected) if expected != '' and actual != '' else ''
    REPORT.append({'Group': group, 'Employee reference': ref, 'Scenario': 'Configuration / cross-check',
                   'Salary component': component, 'Expected Excel amount': expected,
                   'Actual Royal HRMS amount': actual, 'Difference': diff, 'Result': 'Note' if diff == '' else 'Fail',
                   'Category': category, 'Reason for mismatch': reason})


def tearDownModule():
    folder = os.environ.get('PAYROLL_PARITY_REPORT_DIR')
    if not folder or not REPORT:
        return
    os.makedirs(folder, exist_ok=True)
    fields = list(REPORT[0])
    for group, name in (('IT Team', 'IT_Team_parity_report.csv'), ('Internal', 'Internal_parity_report.csv')):
        with open(os.path.join(folder, name), 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(r for r in REPORT if r['Group'] == group)


# ─── Fixture ──────────────────────────────────────────────────────────────────

class ParityFixture(SalaryFixtureMixin, TestCase):
    """Two branches in one state (Gujarat-style PT slab, ESI on, LWF off):
    IT branch: working-day basis, PF 12% / employer 13%; Internal branch: fixed
    30-day basis, PF not applicable. Sunday weekly off; new LOP & proration rules."""

    attendance = _existing.LopAndProrationRulesTests.attendance
    leave = _existing.LopAndProrationRulesTests.leave
    rules_from = _existing.LopAndProrationRulesTests.rules_from
    period = _existing.SalaryDaysBasisTests.period

    def setUp(self):
        self.make_fixtures()
        StatutoryConfig.objects.filter(state=self.state).update(
            pt_applicable=True, pt_slabs=[{'min': 0, 'max': 11999, 'amount': 0}, {'min': 12000, 'max': None, 'amount': 200}],
            esi_applicable=True, esi_wage_ceiling=D('21000'), esi_employee_rate=D('0.75'), esi_employer_rate=D('3.25'),
            esi_daily_wage_exemption_threshold=D('176'), lwf_applicable=False)
        self.it_branch = self.branch
        BranchPayrollConfig.objects.filter(pk=self.branch_config.pk).update(
            salary_days_basis=BranchPayrollConfig.SALARY_DAYS_WORKING, pf_applicable=True,
            pf_employee_rate=D('12'), pf_employer_rate=D('13'), pf_wage_ceiling=D('15000'))
        city = City.objects.create(name='ParityCity', state=self.state)
        self.int_branch = Branch.objects.create(branch_code='PINT', branch_name='ParityInternal',
                                                status=Branch.STATUS_ACTIVE, state=self.state, city=city)
        self.int_config = BranchPayrollConfig.objects.create(
            branch=self.int_branch, salary_days_basis=BranchPayrollConfig.SALARY_DAYS_FIXED_30, pf_applicable=False)
        self.rules_from(date(2026, 1, 1))
        PayrollSettings.objects.update(enable_reimbursements=True, enable_bonuses=True)
        from apps.attendance.models import WeeklyDayPolicy
        WeeklyDayPolicy.objects.update(is_default=False)
        WeeklyDayPolicy.objects.create(name='Sunday off', policy_code='PSUNOFF', saturday='working', is_default=True)
        cache.clear()
        self._n = 0

    # helpers
    def employee(self, ref, branch, comps, doj=date(2026, 1, 1), pf=None, esi=None, ctc_extra=ZERO):
        self._n += 1
        emp = make_user(f'parity{self._n}@parity.test', role=self.emp_a.role, employee_id=ref, full_name=ref,
                        branch=branch.branch_name, date_of_joining=doj)
        rows = [_row(name, FIXED, value, {'Basic': 'basic', 'HRA': 'hra'}.get(name, 'other'), order=i)
                for i, (name, value) in enumerate(comps.items(), start=1)]
        annual = ((sum(comps.values(), ZERO) + ctc_extra) * 12).quantize(ONE, ROUND_CEILING)
        resp = self.assign(emp, ctc=str(annual), effective='2026-01-01', components=rows)
        self.assertEqual(resp.status_code, 201, resp.data)
        flags = {k: v for k, v in (('pf_eligible', pf), ('esi_eligible', esi)) if v is not None}
        if flags:
            EmployeeSalaryConfig.objects.filter(employee=emp).update(**flags)
        return emp

    def it_employee(self, ref, comps=IT_GRADE, **kw):
        return self.employee(ref, self.it_branch, comps, ctc_extra=roundup(comps['Basic'] * D('0.13')), **kw)

    def int_employee(self, ref, comps=INT_GRADE_A, **kw):
        return self.employee(ref, self.int_branch, comps, **kw)

    def statuses(self, *days, status='absent'):
        return {d: status for d in days}

    def adjust(self, emp, month_start, kind, label, amount):
        PayrollAdjustment.objects.create(employee=emp, month=month_start, type=kind, label=label, amount=D(str(amount)))

    def holiday(self, day):
        from apps.hrms.models import Holiday
        Holiday.objects.create(name='Parity Holiday', date=day)
        cache.clear()

    def process(self, span, branch):
        cycle = self.period(*span, branch=branch)
        process_payroll_cycle(cycle)
        return cycle

    def slip(self, cycle, emp):
        return EmployeePayslip.objects.get(cycle=cycle, employee=emp)

    def check_totals(self, p, group, ref):
        """Saved Net Pay = saved Gross Earnings - saved Total Deductions, to the paisa: totals are
        built from paise-rounded parts and Gross Earnings includes additions / arrears (Step 1)."""
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)
        return p.net_pay - (p.gross_earnings - p.total_deductions)

    def assertCategories(self, result, expected: dict, others=MATCH):
        for comp, (cat, _diff) in result.items():
            want = expected.get(comp, others)
            if want is None:
                continue
            with self.subTest(component=comp):
                self.assertEqual(cat, want, f'{comp}: diff {_diff}')

    def register_rows(self, cycle) -> dict:
        import openpyxl
        resp = self.api.get(reverse('payroll-cycle-register', args=[cycle.pk]))
        self.assertEqual(resp.status_code, 200)
        rows = [[c.value for c in r] for r in openpyxl.load_workbook(io.BytesIO(resp.content)).active.iter_rows()]
        head = next(i for i, r in enumerate(rows) if r and r[0] == 'S.No')
        col = {h: i for i, h in enumerate(rows[head])}
        return {r[col['Employee ID']]: {h: r[i] for h, i in col.items()} for r in rows[head + 1:]
                if r and r[col['Employee ID']]}

    def confirm_transfer(self, cycle, employees) -> dict:
        """Test database only: bank snapshot of each payslip's amount (no money moves, no notifications)."""
        for i, e in enumerate(employees, start=1):
            EmployeeProfile.objects.update_or_create(user=e, defaults={
                'account_number': f'99990000{i:04d}', 'ifsc_code': 'TEST0000001',
                'account_holder_name': e.full_name, 'bank_name': 'Test Bank'})
        EmployeePayslip.objects.filter(cycle=cycle).update(status=EmployeePayslip.STATUS_ACKNOWLEDGED)
        resp = self.api.post(reverse('salary-transfer-confirm', kwargs={'cycle_pk': cycle.pk}))
        self.assertEqual(resp.status_code, 200, resp.data)
        return {i.payslip.employee_id: i.amount for i in SalaryTransferItem.objects.filter(batch__cycle=cycle)
                .select_related('payslip')}


# ─── IT Team: working-day basis, 25 working days in November 2026 ─────────────

class ITTeamScenarioTests(ParityFixture):
    G = 'IT Team'
    PF_GAP = {'PF Employee': DEFECT, 'PF Employer': DEFECT, 'Net Pay': DEFECT, 'Total Deductions (excl. LOP)': DEFECT}
    NOT_PRORATED = {f'Earned {k}': MISSING for k in IT_GRADE}

    def outcome(self, ref, scenario, emp, cycle, paid, overrides=None, **excel_kw):
        p = self.slip(cycle, emp)
        self.check_totals(p, self.G, ref)
        return p, compare(self.G, ref, scenario, excel_it(IT_GRADE, paid, **excel_kw), engine_view(p), overrides)

    def test_full_attendance(self):
        e = self.it_employee('SC-IT-FULL')
        self.attendance(e, *NOV)
        cycle = self.process(NOV, self.it_branch)
        p, r = self.outcome('SC-IT-FULL', 'Full attendance', e, cycle, 25)
        self.assertEqual((p.total_working_days, p.lop_days), (25, D('0')))
        self.assertEqual((p.gross_earnings, p.pf_employee, p.pf_employer, p.pt_deduction, p.net_pay),
                         (D('26667.00'), D('1680.00'), D('1820.00'), D('200.00'), D('24787.00')))
        self.assertCategories(r, {'Final Payable': MISSING, 'Earned CTC': MISSING})

    def test_one_and_multiple_lop_days(self):
        one, three = self.it_employee('SC-IT-LOP1'), self.it_employee('SC-IT-LOP3')
        self.attendance(one, *NOV, statuses=self.statuses(date(2026, 11, 11)))
        self.attendance(three, *NOV, statuses=self.statuses(date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 30)))
        cycle = self.process(NOV, self.it_branch)
        p1, r1 = self.outcome('SC-IT-LOP1', 'One-day LOP', one, cycle, 24)
        p3, r3 = self.outcome('SC-IT-LOP3', 'Three LOP days', three, cycle, 22)
        self.assertEqual((p3.lop_days, p3.lop_deduction), (D('3.0'), D('3200.04')))      # 26667 / 25 x 3
        self.assertEqual(p3.pf_employee, D('1680.00'))                                  # full Basic, not earned
        gaps = {**self.NOT_PRORATED, **self.PF_GAP, 'Earned Gross': ROUNDING, 'Final Payable': MISSING,
                'Earned CTC': MISSING}
        self.assertCategories(r1, gaps)
        self.assertCategories(r3, gaps)
        self.assertEqual(r3['Earned Gross'][1], D('-0.04'))
        self.assertEqual(r3['PF Employee'][1], D('201.00'))                            # 1680 vs ROUNDUP(12320 x 12%)

    def test_half_day_is_half_lop_but_the_excel_counts_it_as_a_full_day(self):
        e = self.it_employee('SC-IT-HALF')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 12), status='half_day'))
        cycle = self.process(NOV, self.it_branch)
        why = (EXCEL, 'Excel paid-days formula COUNTIF(..."HD") counts a half day as a full present day; the engine '
                      'deducts 0.5 day')
        p, r = self.outcome('SC-IT-HALF', 'Half-day LOP', e, cycle, 25, overrides={'*': why})
        self.assertEqual((p.lop_days, p.lop_deduction), (D('0.5'), D('533.34')))
        self.assertCategories(r, {**self.NOT_PRORATED, 'Earned Gross': EXCEL, 'Net Pay': EXCEL,
                                  'Final Payable': MISSING, 'Earned CTC': MISSING})
        # With Excel's intended 24.5 paid days, the result is the usual LOP picture.
        r2 = compare(self.G, 'SC-IT-HALF', 'Half-day LOP (24.5 paid days)', excel_it(IT_GRADE, '24.5'), engine_view(p))
        self.assertCategories(r2, {**self.NOT_PRORATED, **self.PF_GAP, 'Earned Gross': ROUNDING,
                                   'Final Payable': MISSING, 'Earned CTC': MISSING})

    def test_paid_leave_is_paid_and_absence_is_lop(self):
        e = self.it_employee('SC-IT-PL')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3)))
        self.leave(e, date(2026, 11, 2), date(2026, 11, 2), leave_type='casual')       # PL on Monday 2nd
        cycle = self.process(NOV, self.it_branch)
        p, r = self.outcome('SC-IT-PL', 'Paid leave + 1 absent', e, cycle, 24)
        self.assertEqual((p.total_working_days, p.lop_days), (25, D('1.0')))           # leave day is not LOP
        self.assertCategories(r, {**self.NOT_PRORATED, **self.PF_GAP, 'Earned Gross': ROUNDING,
                                  'Final Payable': MISSING, 'Earned CTC': MISSING})

    def test_holiday_reduces_the_working_day_divisor(self):
        e = self.it_employee('SC-IT-HOL')
        self.holiday(date(2026, 11, 10))
        self.attendance(e, *NOV, statuses={date(2026, 11, 10): 'holiday', date(2026, 11, 11): 'absent'})
        cycle = self.process(NOV, self.it_branch)
        why = (CONFIG, 'Excel always divides by a fixed 25; the working-day basis divides by the attendance working '
                       'days (24 with the holiday). No "fixed N days" basis exists')
        p, r = self.outcome('SC-IT-HOL', 'Holiday + 1 absent', e, cycle, 24, overrides={'*': why})
        self.assertEqual((p.total_working_days, p.lop_days, p.identity_snapshot['salary_days']), (24, D('1.0'), 24))
        self.assertEqual(r['Earned Gross'][0], CONFIG)

    def test_sunday_recorded_absent_changes_lop(self):
        # Mirrors the sheet: Fri 27, Sat 28, SUN 29 and Mon 30 marked "A" instead of the 29th being "W".
        e = self.it_employee('SC-IT-SUNA')
        self.attendance(e, *NOV, statuses=self.statuses(*(date(2026, 11, d) for d in (27, 28, 29, 30))))
        cycle = self.process(NOV, self.it_branch)
        why = (DATA, 'Sunday recorded as Absent: the engine counts it as a working day and a 4th LOP day '
                     '(divisor 26); Excel ignores it (22 of 25)')
        p, r = self.outcome('SC-IT-SUNA', 'Sunday marked absent', e, cycle, 22, overrides={'*': why})
        self.assertEqual((p.total_working_days, p.lop_days), (26, D('4.0')))
        self.assertEqual(r['Earned Gross'][0], DATA)

    def test_mid_month_joining(self):
        e = self.it_employee('SC-IT-JOIN', doj=date(2026, 11, 16))
        self.attendance(e, date(2026, 11, 16), NOV[1])
        cycle = self.process(NOV, self.it_branch)
        p, r = self.outcome('SC-IT-JOIN', 'Joined 16-Nov (13 working days)', e, cycle, 13)
        self.assertEqual(p.identity_snapshot['not_employed_days'], 12)
        self.assertEqual(p.identity_snapshot['salary_days'], 25)
        self.assertCategories(r, {**self.NOT_PRORATED, **self.PF_GAP, 'Earned Gross': ROUNDING,
                                  'Final Payable': MISSING, 'Earned CTC': MISSING})

    def test_full_month_absence_gives_negative_net_pay(self):
        e = self.it_employee('SC-IT-ABS')
        self.attendance(e, *NOV, statuses={d: 'absent' for d in (NOV[0] + datetime.timedelta(days=i) for i in range(30))
                                           if d.weekday() != 6})
        cycle = self.process(NOV, self.it_branch)
        why = (DEFECT, 'Nothing earned, but PF (full Basic) is still deducted: negative net pay')
        p, r = self.outcome('SC-IT-ABS', 'Full-month absence', e, cycle, 0,
                            overrides={'PF Employee': why, 'PF Employer': why,
                                       'Net Pay': why, 'Total Deductions (excl. LOP)': why, 'Final Payable': why})
        self.assertEqual((p.lop_days, p.lop_deduction, p.pt_deduction, p.net_pay),
                         (D('25.0'), D('26667.00'), D('0.00'), D('-1680.00')))
        self.assertEqual(r['Professional Tax'][0], MATCH)        # PT on the earned gross (nothing earned)
        self.assertEqual(r['Net Pay'], (DEFECT, D('-1680.00')))

    def test_advance_recovery(self):
        e = self.it_employee('SC-IT-ADV')
        self.attendance(e, *NOV)
        self.adjust(e, NOV[0], PayrollAdjustment.DEDUCTION, 'Salary Advance Recovery', 2000)
        cycle = self.process(NOV, self.it_branch)
        p, r = self.outcome('SC-IT-ADV', 'Advance recovery', e, cycle, 25, advance=2000)
        self.assertEqual(p.net_pay, D('22787.00'))
        self.assertCategories(r, {'Final Payable': MISSING, 'Earned CTC': MISSING})

    def test_intern_without_pf_esi_configuration(self):
        grade = {'Basic': D('9500')}
        default = self.employee('SC-IT-INT1', self.it_branch, grade, pf=False)
        opted_out = self.employee('SC-IT-INT2', self.it_branch, grade, pf=False, esi=False)
        for e in (default, opted_out):
            self.attendance(e, *NOV)
        cycle = self.process(NOV, self.it_branch)
        why = (CONFIG, 'ESI applies by default (gross <= 21,000); the Excel charges none. Switch ESI off for the '
                       'employee if the client confirms they are not covered')
        r1 = compare(self.G, 'SC-IT-INT1', 'Intern, statutory defaults', excel_it(grade, 25, pf=False),
                     engine_view(self.slip(cycle, default)), {'*': why})
        r2 = compare(self.G, 'SC-IT-INT2', 'Intern, ESI switched off', excel_it(grade, 25, pf=False),
                     engine_view(self.slip(cycle, opted_out)))
        self.assertEqual(r1['ESIC Employee'], (CONFIG, D('71.25')))                    # 0.75% of 9,500
        self.assertCategories(r2, {'Earned CTC': MISSING})


# ─── Internal: fixed 30-day basis, September 2026 ─────────────────────────────

class InternalScenarioTests(ParityFixture):
    G = 'Internal'

    def outcome(self, ref, scenario, emp, cycle, paid, comps=INT_GRADE_A, overrides=None, **excel_kw):
        p = self.slip(cycle, emp)
        self.check_totals(p, self.G, ref)
        return p, compare(self.G, ref, scenario, excel_internal(comps, paid, **excel_kw), engine_view(p), overrides)

    def earned_missing(self, comps=INT_GRADE_A):
        return {f'Earned {k}': MISSING for k in comps}

    def test_full_attendance(self):
        e = self.int_employee('SC-INT-FULL')
        self.attendance(e, *SEP)
        cycle = self.process(SEP, self.int_branch)
        p, r = self.outcome('SC-INT-FULL', 'Full attendance', e, cycle, 30)
        self.assertEqual((p.gross_earnings, p.pf_employee, p.esi_employee, p.pt_deduction, p.net_pay),
                         (D('30000.00'), D('0.00'), D('0.00'), D('200.00'), D('29800.00')))
        self.assertCategories(r, {'Earned CTC': MISSING})

    def test_one_and_multiple_lop_days_fixed_30(self):
        eight = self.int_employee('SC-INT-LOP8')
        one = self.int_employee('SC-INT-LOP1', comps=INT_GRADE_B, esi=False)
        absent8 = [date(2026, 9, d) for d in (1, 2, 3, 4, 5, 7, 8, 9)]
        self.attendance(eight, *SEP, statuses=self.statuses(*absent8))
        self.attendance(one, *SEP, statuses=self.statuses(date(2026, 9, 10)))
        cycle = self.process(SEP, self.int_branch)
        p8, r8 = self.outcome('SC-INT-LOP8', 'Eight LOP days', eight, cycle, 22)
        p1, r1 = self.outcome('SC-INT-LOP1', 'One-day LOP', one, cycle, 29, comps=INT_GRADE_B)
        self.assertEqual((p8.lop_deduction, p8.identity_snapshot['salary_days']), (D('8000.00'), 30))
        self.assertCategories(r8, {**self.earned_missing(), 'Earned CTC': MISSING})
        self.assertCategories(r1, {**self.earned_missing(INT_GRADE_B), 'Earned CTC': MISSING})

    def test_half_day_lop(self):
        e = self.int_employee('SC-INT-HALF', comps=INT_GRADE_B, esi=False)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 11), status='half_day'))
        cycle = self.process(SEP, self.int_branch)
        p, r = self.outcome('SC-INT-HALF', 'Half-day LOP', e, cycle, '29.5', comps=INT_GRADE_B)
        self.assertEqual((p.lop_days, p.lop_deduction), (D('0.5'), D('250.00')))
        self.assertIn(r['Earned Gross'][0], (MATCH, ROUNDING))

    def test_extra_work_payment_alone_is_included_in_gross_earnings(self):
        # Like the sheet's "worked instead of another employee, 350 for 3 days", with no reimbursement or
        # bonus entered: Gross Earnings and Net Pay both include the 350, counted once.
        e = self.int_employee('SC-INT-XTRA', comps=INT_GRADE_B, esi=False)
        self.attendance(e, *SEP)
        self.adjust(e, SEP[0], PayrollAdjustment.ADDITION, 'Extra Work Pay', 350)
        cycle = self.process(SEP, self.int_branch)
        p, r = self.outcome('SC-INT-XTRA', 'Extra-work payment only', e, cycle, 30, comps=INT_GRADE_B, additions=350)
        self.assertEqual((p.gross_earnings, p.adjustments_earning, p.net_pay), (D('15350.00'), D('350.00'), D('15150.00')))
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)
        self.assertEqual((r['Earned Gross'], r['Net Pay']), ((MATCH, D('0.00')), (MATCH, D('0.00'))))

    def test_mid_month_joining_pays_employed_days_of_30(self):
        e = self.int_employee('SC-INT-JOIN', doj=date(2026, 9, 17))
        self.attendance(e, date(2026, 9, 17), SEP[1])
        cycle = self.process(SEP, self.int_branch)
        p, r = self.outcome('SC-INT-JOIN', 'Joined 17-Sep (14 of 30 days)', e, cycle, 14)
        self.assertEqual((p.lop_days, p.identity_snapshot['not_employed_days']), (D('0'), 16))
        self.assertEqual(r['Earned Gross'], (MATCH, D('0.00')))
        self.assertCategories(r, {**self.earned_missing(), 'Earned CTC': MISSING})

    def test_arrears_extra_work_travel_reimbursement_and_advance(self):
        e = self.int_employee('SC-INT-ADJ', comps=INT_GRADE_B, esi=False)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 14), date(2026, 9, 15)))
        self.adjust(e, SEP[0], PayrollAdjustment.ARREAR, 'Arrear', 350)
        self.adjust(e, SEP[0], PayrollAdjustment.ADDITION, 'Extra Work Pay', 500)
        self.adjust(e, SEP[0], PayrollAdjustment.ADDITION, 'Travel Allowance', 1333)
        self.adjust(e, SEP[0], PayrollAdjustment.DEDUCTION, 'Salary Advance Recovery', 2000)
        cycle = self.process(SEP, self.int_branch)
        slip = self.slip(cycle, e)
        resp = self.api.patch(reverse('payslip-reimb-bonus', args=[slip.pk]), {'reimbursements': '400'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        p, r = self.outcome('SC-INT-ADJ', 'Arrear + extra work + travel + reimbursement + advance, 2 LOP', e, cycle,
                            28, comps=INT_GRADE_B, additions=350 + 500 + 1333 + 400, advance=2000)
        self.assertEqual((p.adjustments_earning, p.reimbursements, p.adjustments_deduction),
                         (D('2183.00'), D('400.00'), D('2000.00')))
        self.assertCategories(r, {**self.earned_missing(INT_GRADE_B), 'Earned Gross': None, 'Net Pay': None,
                                  'Final Payable': None, 'Earned CTC': MISSING})
        self.assertIn(r['Net Pay'][0], (MATCH, ROUNDING))

    def test_default_esi_versus_the_sheet(self):
        e = self.int_employee('SC-INT-ESI', comps=INT_GRADE_B)
        self.attendance(e, *SEP)
        cycle = self.process(SEP, self.int_branch)
        why = (CONFIG, 'ESI applies by default (gross 15,000 <= 21,000); the Excel charges none. Confirm coverage, '
                       'then switch ESI off per employee if not covered')
        p, r = self.outcome('SC-INT-ESI', 'Statutory ESI default', e, cycle, 30, comps=INT_GRADE_B,
                            overrides={'*': why})
        self.assertEqual(r['ESIC Employee'], (CONFIG, D('112.50')))

    def test_full_month_absence_still_pays_weekly_offs(self):
        e = self.int_employee('SC-INT-ABS', comps=INT_GRADE_B, esi=False)
        absent = {d: 'absent' for d in (SEP[0] + datetime.timedelta(days=i) for i in range(30)) if d.weekday() != 6}
        self.attendance(e, *SEP, statuses=absent)
        cycle = self.process(SEP, self.int_branch)
        policy = (CONFIG, 'Fixed-30 deducts only the 26 absent working days, so the 4 Sundays are still paid; the '
                          'sheet pays 0 days. Needs a policy decision (weekly offs around absence / sandwich rule)')
        p, r = self.outcome('SC-INT-ABS', 'Full-month absence', e, cycle, 0, comps=INT_GRADE_B,
                            overrides={'*': policy})
        # PT on the 2,000 actually earned, not the 15,000 monthly gross.
        self.assertEqual((p.lop_days, p.lop_deduction, p.pt_deduction, p.net_pay),
                         (D('26.0'), D('13000.00'), D('0.00'), D('2000.00')))
        self.assertEqual(r['Professional Tax'][0], MATCH)

    def test_calendar_day_basis_versus_the_30_day_sheet(self):
        e = self.int_employee('SC-INT-CAL')
        self.int_config.salary_days_basis = BranchPayrollConfig.SALARY_DAYS_CALENDAR
        self.int_config.save(update_fields=['salary_days_basis'])
        self.attendance(e, *OCT, statuses=self.statuses(date(2026, 10, 5)))
        cycle = self.process(OCT, self.int_branch)
        why = (CONFIG, 'Calendar basis divides by 31 in October; the Internal sheet always divides by 30')
        p, r = self.outcome('SC-INT-CAL', 'Calendar-day basis, 31-day month, 1 LOP', e, cycle, 29,
                            overrides={'*': why})
        self.assertEqual((p.identity_snapshot['salary_days'], p.lop_deduction), (31, D('967.74')))
        self.assertEqual(r['Earned Gross'], (CONFIG, D('32.26')))

    def test_paid_leave_holiday_and_weekly_offs_fixed_30(self):
        e = self.int_employee('SC-INT-PLH')
        self.holiday(date(2026, 9, 15))
        self.attendance(e, *SEP, statuses={date(2026, 9, 15): 'holiday', date(2026, 9, 16): 'absent'})
        self.leave(e, date(2026, 9, 8), date(2026, 9, 8), leave_type='casual')
        cycle = self.process(SEP, self.int_branch)
        p, r = self.outcome('SC-INT-PLH', 'Paid leave + holiday + 1 absent', e, cycle, 29)
        self.assertEqual((p.lop_days, p.lop_deduction), (D('1.0'), D('1000.00')))
        self.assertEqual(r['Earned Gross'], (MATCH, D('0.00')))


# ─── Draft LOP edit, re-processing, and amount consistency ────────────────────

class LopEditReprocessAndConsistencyTests(ParityFixture):

    def test_draft_lop_edit_then_reprocess_restores_attendance_lop(self):
        # Phase 2: LOP entered in Payroll Days replaces the attendance LOP and is kept through
        # Recompute; resetting it restores the attendance LOP on the next Recompute.
        e = self.it_employee('SC-IT-EDIT')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 30)))
        cycle = self.process(NOV, self.it_branch)
        slip = self.slip(cycle, e)
        resp = self.api.put(reverse('payroll-days-detail', args=[cycle.pk, e.pk]),
                            {'lop_days': '1', 'reason': 'Test: LOP days entered by HR'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)   # approvals reset: re-approved
        cycle.refresh_from_db()
        process_payroll_cycle(cycle)
        edited = self.slip(cycle, e)
        self.assertEqual((edited.lop_days, edited.lop_deduction), (D('1.0'), D('1066.68')))    # 26667 / 25
        self.assertEqual(edited.pf_employee, slip.pf_employee)                                # PF ignores LOP
        self.assertEqual(edited.net_pay, edited.gross_earnings - edited.total_deductions)
        compare('IT Team', 'SC-IT-EDIT', 'Draft LOP edited to 1 day', excel_it(IT_GRADE, 24), engine_view(edited))
        cycle.refresh_from_db()
        process_payroll_cycle(cycle)                                                          # Recompute
        self.assertEqual(self.slip(cycle, e).lop_days, D('1.0'))                              # entry kept
        resp = self.api.delete(reverse('payroll-days-detail', args=[cycle.pk, e.pk]),
                               {'reason': 'Test: back to attendance'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)   # approvals reset: re-approved
        cycle.refresh_from_db()
        process_payroll_cycle(cycle)
        again = self.slip(cycle, e)
        self.assertEqual((again.lop_days, again.lop_deduction), (D('3.0'), D('3200.04')))     # attendance again
        self.assertEqual(EmployeePayslip.objects.filter(cycle=cycle, employee=e).count(), 1)

    def test_payslip_register_and_bank_transfer_amounts_agree(self):
        full, lop = self.it_employee('SC-IT-CONS1'), self.it_employee('SC-IT-CONS2')
        self.attendance(full, *NOV)
        self.attendance(lop, *NOV, statuses=self.statuses(date(2026, 11, 11), date(2026, 11, 12)))
        self.adjust(lop, NOV[0], PayrollAdjustment.DEDUCTION, 'Salary Advance Recovery', 1000)
        cycle = self.process(NOV, self.it_branch)
        slips = {e.employee_id: self.slip(cycle, e) for e in (full, lop)}
        register = self.register_rows(cycle)
        transfer = self.confirm_transfer(cycle, [full, lop])
        for code, p in slips.items():
            with self.subTest(employee=code):
                reg = register[code]
                self.assertEqual(D(str(reg['Net Payable'])).quantize(CENT), p.net_pay)
                self.assertEqual(D(str(reg['Gross Earnings'])).quantize(CENT), p.gross_earnings)
                self.assertEqual(D(str(reg['LOP Days'])), p.lop_days)
                self.assertEqual(transfer[p.employee_id], p.net_pay)
        # Gross Earnings in the register is the full monthly gross; earned gross is not shown.
        self.assertEqual(D(str(register['SC-IT-CONS2']['Gross Earnings'])), D('26667'))
        r = compare('IT Team', 'SC-IT-CONS2', 'Bank transfer vs Final Payable',
                    {'Final Payable': excel_it(IT_GRADE, 23, advance=1000)['Final Payable']},
                    {'Final Payable': transfer[lop.pk]})
        self.assertEqual(r['Final Payable'][0], MISSING)


# ─── The client's own workbooks (only when their paths are given) ──────────────

def _norm(name) -> str:
    return ' '.join(str(name or '').lower().split())


def _in_month(value, year, month) -> date | None:
    if isinstance(value, datetime.datetime):
        value = value.date()
    if isinstance(value, (int, float)):
        value = date(1899, 12, 30) + datetime.timedelta(days=int(value))
    return value if isinstance(value, date) and (value.year, value.month) == (year, month) else None


def _num(value) -> Decimal:
    return D(str(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) else ZERO


class ClientWorkbookParityTests(ParityFixture):
    """Every employee row of the supplied sheets, through the real engine. Configured to
    match the client where the engine allows it (PF / ESI switched off per employee where
    the sheet charges none — each such switch is reported as a configuration difference).
    Asserts only internal consistency; the differences go to the reports."""

    @skipUnless(os.environ.get('PAYROLL_PARITY_IT_XLSX'), 'PAYROLL_PARITY_IT_XLSX not set')
    def component_mode(self, branch, rounding):
        """PAYROLL_PARITY_PRORATION=component: the branch (test database only) on component-wise
        earned salary with the given rounding — Phase 2 comparison; default runs are unchanged."""
        if os.environ.get('PAYROLL_PARITY_PRORATION') == 'component':
            BranchPayrollConfig.objects.filter(branch=branch).update(
                proration_method=BranchPayrollConfig.PRORATION_COMPONENT, earned_rounding=rounding)
        # PAYROLL_PARITY_SALARY_DAYS=scheduled_days: the branch on the Scheduled working days basis.
        basis = os.environ.get('PAYROLL_PARITY_SALARY_DAYS')
        if basis:
            BranchPayrollConfig.objects.filter(branch=branch).update(salary_days_basis=basis)
        # PAYROLL_PARITY_PF_WAGES=earned / PAYROLL_PARITY_PF_ROUNDING=up: PF on the earned wages,
        # rounded as given. PAYROLL_PARITY_WITHHOLD_PA=1: Performance Allowance withheld (role).
        extra = {k: os.environ[e] for k, e in (('pf_wages_on', 'PAYROLL_PARITY_PF_WAGES'),
                                              ('pf_rounding', 'PAYROLL_PARITY_PF_ROUNDING')) if os.environ.get(e)}
        if os.environ.get('PAYROLL_PARITY_WITHHOLD_PA'):
            extra['withhold_performance_allowance'] = True
        if extra:
            BranchPayrollConfig.objects.filter(branch=branch).update(**extra)

    def pa_role_mode(self, employees):
        """PAYROLL_PARITY_WITHHOLD_PA=1: the Performance Allowance components get the PA role
        (as HR's per-employee revision mapping would), test database only."""
        if os.environ.get('PAYROLL_PARITY_WITHHOLD_PA'):
            from apps.payroll.models import EmployeeSalaryComponent, SalaryComponent
            EmployeeSalaryComponent.objects.filter(
                salary_config__employee__in=employees, name='Performance Allowance',
            ).update(role=SalaryComponent.ROLE_PERFORMANCE_ALLOWANCE)

    def test_it_team_workbook(self):
        import openpyxl
        self.component_mode(self.it_branch, BranchPayrollConfig.ROUND_UP)
        wb = openpyxl.load_workbook(os.environ['PAYROLL_PARITY_IT_XLSX'], data_only=True)
        reg, att, pay = wb['Nov-26'], wb['Sheet1'], wb['Payable']
        codes = {'P': 'present', 'A': 'absent', 'W': 'weekly_off', 'HD': 'half_day'}
        days = [NOV[0] + datetime.timedelta(days=i) for i in range(30)]
        att_rows = {_norm(att.cell(r, 2).value): r for r in range(3, att.max_row + 1) if att.cell(r, 2).value}
        payable = {_norm(pay.cell(r, 3).value): pay.cell(r, 4).value for r in range(2, pay.max_row + 1)
                   if pay.cell(r, 3).value}
        rows, employees = [], {}
        for r in range(5, reg.max_row + 1):
            if not isinstance(reg[f'A{r}'].value, (int, float)):
                continue
            ref = f'IT-{len(rows) + 1:02d}'
            g = lambda c: reg[f'{c}{r}'].value
            comps = {'Basic': _num(g('I')), 'HRA': _num(g('J')), 'Performance Allowance': _num(g('K')),
                     'Bonus': _num(g('L'))}
            comps = {k: v for k, v in comps.items() if v or k == 'Basic'}
            pf_off = _num(g('S')) == 0
            gross = sum(comps.values(), ZERO)
            esi_off = gross <= 21000          # the sheet has no ESIC at all
            e = self.employee(ref, self.it_branch, comps, doj=_in_month(g('E'), 2026, 11) or date(2026, 1, 1),
                              pf=False if pf_off else None, esi=False if esi_off else None,
                              ctc_extra=_num(g('Y')))
            ar = att_rows.get(_norm(g('C')))
            notes = []
            if ar:
                statuses, leave_days = {}, []
                for i, d in enumerate(days):
                    code = str(att.cell(ar, 4 + i).value or '').strip().upper()
                    if code == 'PL':
                        leave_days.append(d)
                    elif code in codes:
                        statuses[d] = codes[code]
                    elif code:
                        notes.append(f'unknown code {code}')
                self.attendance(e, *NOV, statuses=statuses)
                for d in leave_days:
                    self.leave(e, d, d, leave_type='casual')
            else:                                                   # paid days typed in: absent from the end
                missing = int(_num(g('F')) - _num(g('G')))
                work = [d for d in days if d.weekday() != 6]
                self.attendance(e, *NOV, statuses=self.statuses(*work[len(work) - missing:]) if missing else None)
                notes.append('no attendance row: paid days typed into the register')
            if _num(g('U')):
                self.adjust(e, NOV[0], PayrollAdjustment.DEDUCTION, 'Advance', _num(g('U')))
            rows.append((ref, r, e, esi_off, notes))
            employees[ref] = e
        self.pa_role_mode(list(employees.values()))
        cycle = self.process(NOV, self.it_branch)
        if os.environ.get('PAYROLL_PARITY_APPLY_EXCEL_NCP'):
            # Payroll Days (Phase 2): where attendance gives a different LOP from the sheet's NCP,
            # HR enters the sheet's NCP for the run (test database only), then Recompute — twice,
            # to show the entries persist.
            for ref, r, e, esi_off, notes in rows:
                ncp = _num(reg[f'H{r}'].value)
                if self.slip(cycle, e).lop_days != ncp:
                    resp = self.api.put(reverse('payroll-days-detail', args=[cycle.pk, e.pk]),
                                        {'lop_days': str(ncp), 'reason': 'NCP as per the client Nov-26 register'},
                                        format='json')
                    self.assertEqual(resp.status_code, 200, resp.data)
                    notes.append(f'Payroll Days: Excel NCP {ncp} entered (attendance LOP was replaced)')
            for _ in range(2):
                PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
                cycle.refresh_from_db()
                process_payroll_cycle(cycle)
            for ref, r, e, esi_off, notes in rows:
                self.assertEqual(self.slip(cycle, e).lop_days, _num(reg[f'H{r}'].value), ref)
        register = self.register_rows(cycle)
        transfer = self.confirm_transfer(cycle, list(employees.values()))
        for ref, r, e, esi_off, notes in rows:
            g = lambda c: reg[f'{c}{r}'].value
            p = self.slip(cycle, e)
            self.check_totals(p, 'IT Team', ref)
            self.assertEqual(D(str(register[ref]['Net Payable'])).quantize(CENT), p.net_pay)
            self.assertEqual(transfer[e.pk], payslip_amount_payable(p))     # the bank transfer pays Final Payable
            excel_ncp = _num(g('H'))
            expected = {'Earned Basic': g('N'), 'Earned HRA': g('O'), 'Earned Bonus': g('P') if _num(g('L')) else None,
                        'Earned Performance Allowance': g('Q') if _num(g('K')) else None, 'Earned Gross': g('R'),
                        'PF Employee': _num(g('S')), 'PF Employer': _num(g('Y')), 'ESIC Employee': ZERO,
                        'Professional Tax': _num(g('T')), 'Advance / Deductions': _num(g('U')),
                        'Total Deductions (excl. LOP)': _num(g('W')), 'Net Pay': g('X'), 'Final Payable': g('AE'),
                        'Earned CTC': g('AA')}
            overrides = {}
            if p.lop_days != excel_ncp:
                overrides['*'] = (DATA, f'Engine LOP {p.lop_days} on {p.total_working_days} working days vs Excel NCP '
                                        f'{excel_ncp} of 25 ({"; ".join(notes) or "attendance codes differ, e.g. Sunday marked A"})')
            compare('IT Team', ref, 'Nov-26 register', expected, engine_view(p, transfer[e.pk]), overrides)
            if esi_off:
                note('IT Team', ref, 'ESI switched off for this employee', CONFIG,
                     'Gross <= 21,000: the engine would charge ESI by default; the sheet has no ESIC')
            sheet_payable = payable.get(_norm(g('C')))
            if sheet_payable is not None and _num(sheet_payable) != _num(g('AE')):
                note('IT Team', ref, 'Payable sheet vs register Final Payable', EXCEL,
                     'The Payable (bank) sheet disagrees with the wage register',
                     expected=_num(g('AE')), actual=_num(sheet_payable))

    @skipUnless(os.environ.get('PAYROLL_PARITY_INTERNAL_XLSX'), 'PAYROLL_PARITY_INTERNAL_XLSX not set')
    def test_internal_workbook(self):
        import openpyxl
        self.component_mode(self.int_branch, BranchPayrollConfig.ROUND_NEAREST)
        ws = openpyxl.load_workbook(os.environ['PAYROLL_PARITY_INTERNAL_XLSX'], data_only=True)['INTERNAL']
        work = [d for d in (SEP[0] + datetime.timedelta(days=i) for i in range(30)) if d.weekday() != 6]
        rows, employees = [], {}
        for r in range(2, ws.max_row + 1):
            if not isinstance(ws[f'C{r}'].value, str) or not isinstance(ws[f'J{r}'].value, (int, float)):
                continue
            ref = f'INT-{len(rows) + 1:02d}'
            g = lambda c: ws[f'{c}{r}'].value
            comps = {'Basic': _num(g('J')), 'HRA': _num(g('K')), 'Bonus': _num(g('L')),
                     'Other Allowance': _num(g('M')), 'Medical Allowance': _num(g('N'))}
            comps = {k: v for k, v in comps.items() if v or k == 'Basic'}
            gross = sum(comps.values(), ZERO)
            esi_off = gross <= 21000 and _num(g('X')) == 0
            doj = _in_month(g('F'), 2026, 9)
            e = self.employee(ref, self.int_branch, comps, doj=doj or date(2025, 1, 1), esi=False if esi_off else None)
            ncp = _num(g('I'))
            if doj:
                self.attendance(e, doj, SEP[1])
            else:
                full, half = int(ncp), ncp - int(ncp)
                statuses = self.statuses(*work[:full])
                if half:
                    statuses[work[full]] = 'half_day'
                self.attendance(e, *SEP, statuses=statuses)
            for col, kind, label in (('T', PayrollAdjustment.ARREAR, 'Arrear / Reimbursement'),
                                     ('U', PayrollAdjustment.ADDITION, 'Travel Allowance'),
                                     ('AA', PayrollAdjustment.DEDUCTION, 'Other'),
                                     ('AB', PayrollAdjustment.DEDUCTION, 'Advance'),
                                     ('AC', PayrollAdjustment.DEDUCTION, 'Uniform & ID Card')):
                if _num(g(col)):
                    self.adjust(e, SEP[0], kind, label, _num(g(col)))
            rows.append((ref, r, e, esi_off))
            employees[ref] = e
        cycle = self.process(SEP, self.int_branch)
        register = self.register_rows(cycle)
        transfer = self.confirm_transfer(cycle, list(employees.values()))
        for ref, r, e, esi_off in rows:
            g = lambda c: ws[f'{c}{r}'].value
            p = self.slip(cycle, e)
            self.check_totals(p, 'Internal', ref)
            self.assertEqual(D(str(register[ref]['Net Payable'])).quantize(CENT), p.net_pay)
            self.assertEqual(transfer[e.pk], p.net_pay)
            deductions = sum((_num(g(c)) for c in ('AA', 'AB', 'AC')), ZERO)
            expected = {'Earned Basic': g('P'), 'Earned HRA': g('Q') if _num(g('K')) else None,
                        'Earned Bonus': g('R') if _num(g('L')) else None,
                        'Earned Other Allowance': g('S') if _num(g('M')) else None,
                        'Additions (arrear / extra work / travel / reimbursement)': _num(g('T')) + _num(g('U')),
                        'Earned Gross': g('V'), 'PF Employee': _num(g('W')), 'ESIC Employee': _num(g('X')),
                        'Professional Tax': _num(g('Y')), 'Advance / Deductions': deductions,
                        'Total Deductions (excl. LOP)': g('AD'), 'Net Pay': g('AE'), 'Final Payable': g('AE'),
                        'Earned CTC': g('AL')}
            compare('Internal', ref, 'INTERNAL sheet', expected, engine_view(p, transfer[e.pk]))
            if esi_off:
                note('Internal', ref, 'ESI switched off for this employee', CONFIG,
                     'Gross <= 21,000: the engine would charge ESI by default; the sheet charges none')
