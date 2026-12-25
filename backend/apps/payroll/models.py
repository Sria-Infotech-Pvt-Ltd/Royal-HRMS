import datetime
import uuid
from django.db import models
from django.conf import settings

from core.encrypted_fields import EncryptedCharField
from core.storage import AuthenticatedRawMediaCloudinaryStorage, payslip_upload_path

# Payslip layouts (frontend renders each from the same stored payslip data).
PAYSLIP_TEMPLATE_STANDARD = 'standard'
PAYSLIP_TEMPLATE_WAGE_SLIP = 'wage_slip'
PAYSLIP_TEMPLATE_TABULAR = 'tabular'
PAYSLIP_TEMPLATE_CHOICES = [
    (PAYSLIP_TEMPLATE_STANDARD, 'Standard'),
    (PAYSLIP_TEMPLATE_WAGE_SLIP, 'Wage slip (salary head / actual / earning / deduction)'),
    (PAYSLIP_TEMPLATE_TABULAR, 'Tabular (employee details, earnings | deductions table)'),
]

# Payslip components that can be switched off (presentation only — amounts, totals and
# payroll records never change). Company default: PayrollSettings.payslip_hidden; a branch
# may replace it (BranchPayrollConfig.payslip_hidden, None = company setting). Applied live
# to the screen views and draft PDFs; a published payslip's stored PDF is never rebuilt.
#   kind 'show': the detail is printed or not.
#   kind 'zero': a row that some layouts print as 0 — hidden only while its amount is 0
#                (a non-zero amount is always printed, so the payslip still adds up).
# Not listed (always shown): employee name and ID, pay period, earnings and deductions
# with an amount, Performance Allowance when withheld / released, the totals and Net Pay.
# To add a component: one entry here, then skip it in each layout that prints it
# (apps/payroll/views/ecr.py and frontend components/payroll/*) — the settings screens
# list it automatically.
_ALL_LAYOUTS = (PAYSLIP_TEMPLATE_STANDARD, PAYSLIP_TEMPLATE_WAGE_SLIP, PAYSLIP_TEMPLATE_TABULAR)
PAYSLIP_COMPONENTS = [
    # (key, label, group, layouts, kind)
    ('logo', 'Company logo', 'Company & branch', (PAYSLIP_TEMPLATE_STANDARD, PAYSLIP_TEMPLATE_TABULAR), 'show'),
    ('company_address', 'Company address / Head Office', 'Company & branch', _ALL_LAYOUTS, 'show'),
    ('cin', 'CIN', 'Company & branch', (PAYSLIP_TEMPLATE_STANDARD,), 'show'),
    ('contact_line', 'Contact email and phone', 'Company & branch', (PAYSLIP_TEMPLATE_TABULAR,), 'show'),
    ('principal_employer', 'Client / principal employer', 'Company & branch', (PAYSLIP_TEMPLATE_WAGE_SLIP,), 'show'),
    ('branch', 'Branch / Location', 'Employee details', (PAYSLIP_TEMPLATE_STANDARD, PAYSLIP_TEMPLATE_TABULAR), 'show'),
    ('department', 'Department', 'Employee details', _ALL_LAYOUTS, 'show'),
    ('designation', 'Designation', 'Employee details', _ALL_LAYOUTS, 'show'),
    ('date_of_joining', 'Date of joining', 'Employee details', (PAYSLIP_TEMPLATE_TABULAR,), 'show'),
    ('pan', 'PAN', 'Employee details', (PAYSLIP_TEMPLATE_TABULAR,), 'show'),
    ('attendance', 'Working / paid / LOP days', 'Employee details', _ALL_LAYOUTS, 'show'),
    ('uan', 'UAN', 'UAN, ESIC and bank', _ALL_LAYOUTS, 'show'),
    ('esic_number', 'ESIC number', 'UAN, ESIC and bank', _ALL_LAYOUTS, 'show'),
    ('bank_account', 'Bank account details', 'UAN, ESIC and bank', (PAYSLIP_TEMPLATE_STANDARD, PAYSLIP_TEMPLATE_TABULAR), 'show'),
    ('mode_of_payment', 'Mode of payment', 'UAN, ESIC and bank', (PAYSLIP_TEMPLATE_TABULAR,), 'show'),
    ('pf_row', 'PF', 'PF, ESI and PT rows when 0', (PAYSLIP_TEMPLATE_WAGE_SLIP, PAYSLIP_TEMPLATE_TABULAR), 'zero'),
    ('esi_row', 'ESI', 'PF, ESI and PT rows when 0', (PAYSLIP_TEMPLATE_WAGE_SLIP, PAYSLIP_TEMPLATE_TABULAR), 'zero'),
    ('pt_row', 'Professional Tax', 'PF, ESI and PT rows when 0', (PAYSLIP_TEMPLATE_WAGE_SLIP, PAYSLIP_TEMPLATE_TABULAR), 'zero'),
    ('lwf_row', 'LWF', 'PF, ESI and PT rows when 0', (PAYSLIP_TEMPLATE_WAGE_SLIP, PAYSLIP_TEMPLATE_TABULAR), 'zero'),
    ('other_allowance_row', 'Other Allowance', 'Other rows when 0', (PAYSLIP_TEMPLATE_TABULAR,), 'zero'),
    ('advance_row', 'Advance', 'Other rows when 0', (PAYSLIP_TEMPLATE_TABULAR,), 'zero'),
    ('fixed_deduction_rows', 'Always-shown deduction rows (Food, Shoes, …)', 'Other rows when 0',
     (PAYSLIP_TEMPLATE_WAGE_SLIP, PAYSLIP_TEMPLATE_TABULAR), 'zero'),
    ('net_pay_words', 'Net pay in words', 'Totals and footer', (PAYSLIP_TEMPLATE_TABULAR,), 'show'),
    ('signature_stamp', 'Signatures and company stamp', 'Totals and footer', (PAYSLIP_TEMPLATE_WAGE_SLIP,), 'show'),
    ('footer_note', '“Computer / system generated” note', 'Totals and footer',
     (PAYSLIP_TEMPLATE_STANDARD, PAYSLIP_TEMPLATE_TABULAR), 'show'),
]
PAYSLIP_COMPONENT_KEYS = [c[0] for c in PAYSLIP_COMPONENTS]


def clean_payslip_hidden(value, allow_none=False):
    """A list of component keys, de-duplicated in catalogue order. Raises ValueError for
    anything else (None allowed for a branch: use the company setting)."""
    if value is None and allow_none:
        return None
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise ValueError('Send a list of payslip component keys.')
    unknown = sorted(set(value) - set(PAYSLIP_COMPONENT_KEYS))
    if unknown:
        raise ValueError(f'Unknown payslip component: {", ".join(unknown)}.')
    return [k for k in PAYSLIP_COMPONENT_KEYS if k in set(value)]


class PayrollSettings(models.Model):
    """Company-wide payroll configuration. Only one active record should exist."""

    APPROVAL_L1 = 'L1'
    APPROVAL_L1_L2 = 'L1_L2'
    APPROVAL_CHOICES = [
        (APPROVAL_L1, 'Manager only (L1)'),
        (APPROVAL_L1_L2, 'Manager + HR (L1 + L2)'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle_start_day = models.PositiveSmallIntegerField(
        default=25,
        help_text='Day of month the pay cycle starts (e.g. 25)',
    )
    cycle_end_day = models.PositiveSmallIntegerField(
        default=24,
        help_text='Day of month the pay cycle ends (e.g. 24 of the following month)',
    )
    pay_day = models.PositiveSmallIntegerField(
        default=30,
        help_text='Day of month salary is credited',
    )
    approval_levels = models.CharField(
        max_length=10,
        choices=APPROVAL_CHOICES,
        default=APPROVAL_L1_L2,
    )
    employee_query_window_hours = models.PositiveSmallIntegerField(
        default=24,
        help_text='Hours employees have to raise queries after payslip is sent',
    )
    # Deemed acknowledgement (off by default). When on, a payslip that is still not
    # acknowledged and has no open query when its own query window has closed is
    # acknowledged by the system (acknowledgement_source 'deemed'). Only payslips sent
    # on/after deemed_ack_from — set when it is switched on — so payslips sent before
    # that (and their cycles) are never changed.
    deemed_ack_enabled = models.BooleanField(default=False)
    deemed_ack_from = models.DateTimeField(null=True, blank=True)
    default_working_days_per_month = models.PositiveSmallIntegerField(
        default=26,
        help_text=(
            'Fallback working-days-in-month used for an employee\'s payslip '
            'calculation when no attendance records exist for the cycle yet.'
        ),
    )
    enable_reimbursements = models.BooleanField(default=True)
    enable_bonuses = models.BooleanField(default=True)
    # Payroll cycles starting on or after this date use the leave-LOP and
    # employment-period rules (approved unpaid leave as LOP, joining /
    # last-working-day proration, final-month pay for separated employees).
    # Empty = off: every cycle is calculated exactly as before.
    # Automatic payroll cycles (off by default). 'company' = one company-wide cycle,
    # 'branch' = one cycle per active branch with payroll employees. Created the day
    # after the configured period ends (catch-up until the pay date); approvals,
    # processing and Dispatch stay manual. Paid cycles close when the query window
    # has passed and no query is open.
    AUTO_CYCLES_OFF, AUTO_CYCLES_COMPANY, AUTO_CYCLES_BRANCH = '', 'company', 'branch'
    AUTO_CYCLES_CHOICES = [(AUTO_CYCLES_OFF, 'Off'), (AUTO_CYCLES_COMPANY, 'Company-wide cycle'),
                           (AUTO_CYCLES_BRANCH, 'One cycle per branch')]
    auto_cycle_mode = models.CharField(max_length=10, choices=AUTO_CYCLES_CHOICES, blank=True,
                                       default=AUTO_CYCLES_OFF)
    lop_rules_from = models.DateField(
        null=True, blank=True,
        help_text='Cycles starting on/after this date use leave LOP and joining / last-day proration.',
    )
    # Pre-payroll reminder (off by default): N days before the payroll period ends, at the
    # given time, employees are emailed their missing attendance / missing punches / requests
    # sent back to them, and approvers their pending leave, WFH and attendance requests for
    # the period (apps.payroll.services_prepay_reminder). At most once per person per period per day.
    prepay_reminder_enabled = models.BooleanField(default=False)
    prepay_reminder_days_before = models.PositiveSmallIntegerField(default=3)
    prepay_reminder_time = models.TimeField(default=datetime.time(10, 0))

    # EPF / EDLI statutory rates — configurable so law changes don't require code changes
    eps_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=8.33,
        help_text='Employer EPS contribution % (EPFO-mandated; update when law changes)',
    )
    edli_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=0.50,
        help_text='EDLI contribution % on wages up to edli_wage_ceiling',
    )
    edli_wage_ceiling = models.DecimalField(
        max_digits=10, decimal_places=2, default=15000.00,
        help_text='Monthly wage ceiling for EDLI computation',
    )
    epf_admin_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=0.50,
        help_text='EPF administrative / inspection charges %',
    )

    # Payslip presentation only — none of these affect calculations.
    payslip_template = models.CharField(
        max_length=20, choices=PAYSLIP_TEMPLATE_CHOICES, default=PAYSLIP_TEMPLATE_STANDARD,
    )
    # UAN / ESIC number on payslips: hidden, masked (last 4 digits) or full.
    # Applied server-side in the payslip API, so a hidden/masked number never
    # reaches the browser.
    show_uan = models.BooleanField(default=True)
    mask_uan = models.BooleanField(default=True)
    show_esic = models.BooleanField(default=True)
    mask_esic = models.BooleanField(default=True)
    payslip_stamp = models.FileField(
        upload_to=payslip_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage(),
        null=True, blank=True,
        help_text='Company stamp / authorised signature shown on the wage slip',
    )
    # Deduction rows the wage slip always shows (as 0 when unused), e.g.
    # ["Food", "Shoes", "Accommodation"] — labels only.
    fixed_deduction_rows = models.JSONField(default=list, blank=True)
    # Contact line printed (centred) under the letterhead of the Tabular payslip.
    # Read live, so a change shows on every payslip from then on. A blank phone
    # falls back to the company's official phone.
    payslip_contact_email = models.EmailField(blank=True, default='')
    payslip_contact_phone = models.CharField(max_length=30, blank=True, default='')
    # Company default: payslip components switched off (keys of PAYSLIP_COMPONENTS).
    payslip_hidden = models.JSONField(default=list, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_settings'

    def __str__(self):
        return f'PayrollSettings (cycle {self.cycle_start_day}–{self.cycle_end_day}, pay {self.pay_day})'


class StatutoryConfig(models.Model):
    """Statutory deduction rules per state: PT, ESI, LWF."""

    LWF_MONTHLY = 'monthly'
    LWF_HALFYEARLY = 'halfyearly'
    LWF_ANNUAL = 'annual'
    LWF_FREQUENCY_CHOICES = [
        (LWF_MONTHLY, 'Monthly'),
        (LWF_HALFYEARLY, 'Half-yearly'),
        (LWF_ANNUAL, 'Annual'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    state = models.OneToOneField(
        'branch.State',
        on_delete=models.PROTECT,
        related_name='statutory_config',
    )

    # Professional Tax
    pt_applicable = models.BooleanField(default=False)
    # JSON: [{"min": 0, "max": 10000, "amount": 0}, {"min": 10001, "max": 15000, "amount": 110}, ...]
    pt_slabs = models.JSONField(default=list, blank=True)
    # Which gross the PT slab is looked up on: the salary earned for the month (after LOP /
    # days not employed — the default) or the full monthly gross (before LOP).
    PT_ON_EARNED = 'earned'
    PT_ON_MONTHLY = 'monthly'
    PT_ON_CHOICES = [
        (PT_ON_EARNED, 'Earned gross (after LOP)'),
        (PT_ON_MONTHLY, 'Monthly gross (before LOP)'),
    ]
    pt_wages_on = models.CharField(max_length=10, choices=PT_ON_CHOICES, default=PT_ON_EARNED)

    # ESI (Employee State Insurance)
    esi_applicable = models.BooleanField(default=True)
    esi_wage_ceiling = models.DecimalField(
        max_digits=10, decimal_places=2, default=21000.00,
        help_text='Monthly gross above this exempts employee from ESI',
    )
    esi_employee_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=0.75,
        help_text='Employee contribution %',
    )
    esi_employer_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=3.25,
        help_text='Employer contribution %',
    )
    esi_daily_wage_exemption_threshold = models.DecimalField(
        max_digits=8, decimal_places=2, default=176.00,
        help_text=(
            'An employee averaging at or below this daily wage is exempt from '
            'their own ESI contribution — the employer share is still due '
            'regardless. Government-notified threshold (currently ₹176/day); '
            'kept configurable here rather than fixed in code in case it changes.'
        ),
    )

    # Labour Welfare Fund
    lwf_applicable = models.BooleanField(default=False)
    lwf_employee_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    lwf_employer_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    lwf_frequency = models.CharField(
        max_length=20,
        choices=LWF_FREQUENCY_CHOICES,
        default=LWF_MONTHLY,
    )
    lwf_due_months = models.JSONField(
        default=list, blank=True,
        help_text=(
            'Calendar months (1-12) in which the configured LWF amount is actually '
            'deducted. Ignored when lwf_frequency=monthly (charged every cycle). '
            'Required: exactly 1 month for annual, exactly 2 distinct months for '
            'halfyearly. Interpreted against the payroll cycle\'s start-month (same '
            'convention PayrollAdjustment.month already uses). Left empty for '
            'annual/halfyearly means LWF is not charged until configured.'
        ),
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_statutory_config'

    def __str__(self):
        return f'StatutoryConfig – {self.state.name}'

    def compute_pt(self, monthly_gross):
        """Return PT amount for a given monthly gross salary using the slab table."""
        if not self.pt_applicable:
            return 0
        gross = float(monthly_gross)
        for slab in self.pt_slabs:
            min_val = slab.get('min', 0)
            max_val = slab.get('max')
            amount = slab.get('amount', 0)
            if max_val is None:
                if gross >= min_val:
                    return amount
            elif min_val <= gross <= max_val:
                return amount
        return 0


class SalaryStructure(models.Model):
    """Template that defines how salary is broken down into components."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_default = models.BooleanField(
        default=False,
        help_text='Exactly one structure should be marked as default',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_salary_structures'

    def __str__(self):
        return self.name


class SalaryComponent(models.Model):
    """Individual earning / deduction component within a salary structure."""

    TYPE_EARNING = 'earning'
    TYPE_DEDUCTION = 'deduction'
    TYPE_ALLOWANCE = 'allowance'
    COMPONENT_TYPE_CHOICES = [
        (TYPE_EARNING, 'Earning'),
        (TYPE_DEDUCTION, 'Deduction'),
        (TYPE_ALLOWANCE, 'Allowance'),
    ]

    CALC_PCT_CTC = 'percentage_of_ctc'
    CALC_PCT_BASIC = 'percentage_of_basic'
    CALC_FIXED = 'fixed'
    CALCULATION_TYPE_CHOICES = [
        (CALC_PCT_CTC, '% of CTC'),
        (CALC_PCT_BASIC, '% of Basic'),
        (CALC_FIXED, 'Fixed Amount'),
    ]

    # Which payslip line a component fills. Payroll used to find these by
    # exact name ("Basic", "HRA", "Special Allowance"); the role makes that
    # explicit so renaming a component can't silently zero Basic (and PF).
    ROLE_BASIC = 'basic'
    ROLE_HRA = 'hra'
    ROLE_SPECIAL_ALLOWANCE = 'special_allowance'
    ROLE_OTHER = 'other'
    # Performance Allowance: identifies the component by configuration, not by its
    # name. Calculated, prorated and reported exactly like Other (by its own name).
    # Withheld from Final Payable only where the branch turns on
    # BranchPayrollConfig.withhold_performance_allowance (off by default).
    ROLE_PERFORMANCE_ALLOWANCE = 'performance'
    ROLE_CHOICES = [
        (ROLE_BASIC, 'Basic'),
        (ROLE_HRA, 'HRA'),
        (ROLE_SPECIAL_ALLOWANCE, 'Special Allowance'),
        (ROLE_OTHER, 'Other'),
        (ROLE_PERFORMANCE_ALLOWANCE, 'Performance Allowance'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    structure = models.ForeignKey(
        SalaryStructure,
        on_delete=models.CASCADE,
        related_name='components',
    )
    name = models.CharField(max_length=100)
    component_type = models.CharField(max_length=20, choices=COMPONENT_TYPE_CHOICES)
    calculation_type = models.CharField(max_length=30, choices=CALCULATION_TYPE_CHOICES)
    value = models.DecimalField(
        max_digits=10, decimal_places=4,
        help_text='Percentage (e.g. 40.00 for 40%) or fixed rupee amount',
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_OTHER)
    is_taxable = models.BooleanField(default=True)
    # Component-wise proration (Branch Config → Salary proration = component-wise):
    # reduced to the earned amount for the pay days. Off: always paid in full.
    # Has no effect under the default gross-based LOP deduction.
    prorate = models.BooleanField(default=True, help_text='Reduce for LOP / days not employed (component-wise proration).')
    is_active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_salary_components'
        ordering = ['order', 'name']
        unique_together = [('structure', 'name')]

    def __str__(self):
        return f'{self.structure.name} › {self.name}'


class BranchPayrollConfig(models.Model):
    """Per-branch overrides: salary structure, PF applicability."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.OneToOneField(
        'branch.Branch',
        on_delete=models.PROTECT,
        related_name='payroll_config',
    )
    salary_structure = models.ForeignKey(
        SalaryStructure,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text='Leave blank to use the company default structure',
    )

    # PF (Provident Fund — central, but branch may be exempt)
    PF_WAGE_BASIC_ONLY = 'basic_only'
    PF_WAGE_BASIC_PLUS_ALLOWANCES = 'basic_plus_allowances'
    PF_WAGE_BASIS_CHOICES = [
        (PF_WAGE_BASIC_ONLY, 'Basic salary only (legacy default)'),
        (PF_WAGE_BASIC_PLUS_ALLOWANCES, 'Basic + all allowances except HRA (2019 EPFO ruling)'),
    ]

    pf_applicable = models.BooleanField(default=True)
    pf_employee_rate = models.DecimalField(max_digits=5, decimal_places=2, default=12.00)
    pf_employer_rate = models.DecimalField(max_digits=5, decimal_places=2, default=12.00)
    pf_wage_ceiling = models.DecimalField(
        max_digits=10, decimal_places=2, default=15000.00,
        help_text='PF is calculated on min(pf_wage_basis amount, this ceiling)',
    )
    pf_wage_basis = models.CharField(
        max_length=25, choices=PF_WAGE_BASIS_CHOICES, default=PF_WAGE_BASIC_ONLY,
        help_text=(
            "'basic_only' matches this branch's existing behavior (PF wages = "
            "basic salary alone). The Supreme Court's 2019 ruling on EPF "
            "wages (and Razorpay's documented PF calculation) treats all "
            "allowances except HRA as PF wages — select "
            "'basic_plus_allowances' to opt into that stricter, more "
            "compliant basis. Defaults to the legacy behavior so existing "
            "branches are not silently recalculated; change this explicitly "
            "per branch after confirming with your compliance team."
        ),
    )

    # Payslip presentation for this branch (blank = company setting).
    payslip_template = models.CharField(
        max_length=20, choices=PAYSLIP_TEMPLATE_CHOICES, blank=True, default='',
    )
    # Client / principal employer shown on this branch's wage slips.
    principal_employer_name = models.CharField(max_length=200, blank=True, default='')
    # Payslip components switched off for this branch; None = the company setting.
    payslip_hidden = models.JSONField(null=True, blank=True, default=None)

    # Salary Days Basis: the divisor of the per-day salary used for LOP
    # (per-day salary = monthly gross / salary days). Only the LOP divisor
    # changes; working days, paid days, ESI and statutory exports keep using
    # the attendance working days.
    SALARY_DAYS_WORKING = 'working_days'      # original: attendance working days in the cycle
    SALARY_DAYS_CALENDAR = 'calendar_days'    # days in the payroll cycle, start to end inclusive
    SALARY_DAYS_FIXED_30 = 'fixed_30'         # always 30
    # Days in the payroll cycle less the employee's scheduled weekly offs (weekly-off
    # policy); holidays stay paid days inside it. Independent of attendance records,
    # so missing attendance never shrinks the divisor.
    SALARY_DAYS_SCHEDULED = 'scheduled_days'
    SALARY_DAYS_BASIS_CHOICES = [
        (SALARY_DAYS_WORKING, 'Working days'),
        (SALARY_DAYS_CALENDAR, 'Calendar days'),
        (SALARY_DAYS_FIXED_30, 'Fixed 30 days'),
        (SALARY_DAYS_SCHEDULED, 'Scheduled working days'),
    ]
    salary_days_basis = models.CharField(
        max_length=15, choices=SALARY_DAYS_BASIS_CHOICES, default=SALARY_DAYS_WORKING,
        help_text='Divisor of the per-day salary for LOP. Working days keeps the original calculation.',
    )
    # Calendar days only: non-payable weekdays, taken out of the salary days of each
    # payroll period (e.g. Sunday: Nov 2026 = 30 - 5 = 25, Dec 2026 = 31 - 4 = 27).
    # Every other day — a paid weekly off such as Saturday, holidays — stays inside, paid.
    # Empty (the default) = every calendar day, exactly as before. Payroll only: weekly-off
    # assignments, attendance and leave are not changed by it.
    WEEKDAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
    salary_excluded_weekdays = models.JSONField(
        default=list, blank=True,
        help_text='Calendar days basis: weekdays excluded from the salary days (non-payable), e.g. ["sunday"].',
    )
    # Off: LOP days (absence, unpaid leave, late marks) are still recorded and
    # shown, but no salary is deducted for them. Employment-period proration
    # (joining / last working day) is not LOP and always applies.
    lop_deduction_enabled = models.BooleanField(
        default=True,
        help_text='Deduct salary for LOP days. Off: LOP is recorded but not deducted.',
    )
    # How LOP / days not employed reduce pay. Gross-based (default, existing
    # branches): monthly gross less one LOP line and one not-employed line.
    # Component-wise: each component paid for the pay days (Earned = Monthly x
    # Pay Days / Month Calculation Days), components with prorate off in full;
    # no LOP / not-employed deduction line. Day basis: salary_days_basis above.
    PRORATION_GROSS_LOP = 'gross_lop'
    PRORATION_COMPONENT = 'component_earned'
    PRORATION_CHOICES = [
        (PRORATION_GROSS_LOP, 'Gross-based LOP deduction'),
        (PRORATION_COMPONENT, 'Component-wise earned salary'),
    ]
    proration_method = models.CharField(max_length=20, choices=PRORATION_CHOICES, default=PRORATION_GROSS_LOP)
    # Whole-rupee rounding of each earned component (component-wise proration only).
    ROUND_NONE = 'none'
    ROUND_NEAREST = 'nearest'
    ROUND_UP = 'up'
    ROUND_DOWN = 'down'
    ROUNDING_CHOICES = [
        (ROUND_NONE, 'No whole-rupee rounding'),
        (ROUND_NEAREST, 'Nearest rupee'),
        (ROUND_UP, 'Round up'),
        (ROUND_DOWN, 'Round down'),
    ]
    earned_rounding = models.CharField(max_length=10, choices=ROUNDING_CHOICES, default=ROUND_NONE)

    # PF wages: the monthly amounts (existing behaviour, the default) or the amounts
    # earned for the pay days (after LOP / days not employed). pf_wage_basis still
    # decides which components count; the PF ceiling and rates apply either way.
    PF_WAGES_MONTHLY = 'monthly'
    PF_WAGES_EARNED = 'earned'
    PF_WAGES_CHOICES = [
        (PF_WAGES_MONTHLY, 'Monthly wages'),
        (PF_WAGES_EARNED, 'Earned wages (for the pay days)'),
    ]
    pf_wages_on = models.CharField(max_length=10, choices=PF_WAGES_CHOICES, default=PF_WAGES_MONTHLY)
    # Whole-rupee rounding of the PF amounts (none = to the paisa, as before).
    pf_rounding = models.CharField(max_length=10, choices=ROUNDING_CHOICES, default=ROUND_NONE)

    # Withhold the earned Performance Allowance (component role) from Final Payable.
    # Net Pay, gross and statutory amounts are unchanged; the amount is kept as the
    # employee's outstanding balance until released (PayrollAdjustment PA release).
    withhold_performance_allowance = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_branch_config'

    def __str__(self):
        return f'BranchPayrollConfig – {self.branch.branch_name}'

    def excluded_weekdays(self) -> frozenset:
        """Non-payable weekdays in force: only under Calendar days, valid names only."""
        if (self.salary_days_basis or self.SALARY_DAYS_WORKING) != self.SALARY_DAYS_CALENDAR:
            return frozenset()
        return frozenset(d for d in (self.salary_excluded_weekdays or []) if d in self.WEEKDAYS)


class EmployeeSalaryConfig(models.Model):
    """Per-employee CTC and optional structure override. Multiple records = history."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='salary_configs',
    )
    annual_ctc = models.DecimalField(
        max_digits=12, decimal_places=2,
        help_text='Annual CTC in rupees',
    )
    salary_structure = models.ForeignKey(
        SalaryStructure,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text='Leave blank to use branch/company default',
    )
    effective_from = models.DateField()
    # Statutory eligibility for this employee. None (default) = follow the
    # branch / state policy exactly as before; False = not deducted even when
    # the policy applies; True = follow the policy (it cannot force a
    # deduction the policy doesn't apply). Copied onto new revisions.
    pf_eligible = models.BooleanField(null=True, blank=True)
    esi_eligible = models.BooleanField(null=True, blank=True)
    pt_applicable = models.BooleanField(null=True, blank=True)
    # Latest revision saved for the employee (what the screens show as
    # "current"). Payroll picks the revision applicable to each cycle by
    # effective date — see services_salary_components.applicable_configs.
    is_active = models.BooleanField(default=True)
    # The shared structure this revision's components were copied from
    # (employee pick → branch → company default at save time). Display only:
    # payroll uses the copied EmployeeSalaryComponent rows, not this.
    template_structure = models.ForeignKey(
        SalaryStructure,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    # Who saved this revision (null for revisions saved before this was recorded).
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_employee_salary_config'
        ordering = ['-effective_from']

    def __str__(self):
        return f'{self.employee.full_name} – ₹{self.annual_ctc}/yr from {self.effective_from}'

    @property
    def monthly_ctc(self):
        return self.annual_ctc / 12


class EmployeeSalaryComponent(models.Model):
    """
    One salary component of one employee's salary revision — a snapshot, so
    later edits to the shared structure (or to another employee) never change
    it. A revision with no rows (older records, onboarding / bulk-import
    configs) is still calculated from the live structure as before.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    salary_config = models.ForeignKey(
        EmployeeSalaryConfig,
        on_delete=models.CASCADE,
        related_name='components',
    )
    # The template component this row was copied from; null for components
    # added only for this employee (or if the template row is later removed).
    source_component = models.ForeignKey(
        SalaryComponent,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    name = models.CharField(max_length=100)
    component_type = models.CharField(max_length=20, choices=SalaryComponent.COMPONENT_TYPE_CHOICES)
    calculation_type = models.CharField(max_length=30, choices=SalaryComponent.CALCULATION_TYPE_CHOICES)
    role = models.CharField(
        max_length=20, choices=SalaryComponent.ROLE_CHOICES, default=SalaryComponent.ROLE_OTHER,
    )
    value = models.DecimalField(
        max_digits=10, decimal_places=4,
        help_text='Percentage (e.g. 40.00 for 40%) or fixed monthly rupee amount',
    )
    # Monthly amount at save time, for display/history. Payroll recalculates
    # from calculation_type + value + the revision's CTC.
    monthly_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_taxable = models.BooleanField(default=True)
    prorate = models.BooleanField(default=True, help_text='Reduce for LOP / days not employed (component-wise proration).')
    is_enabled = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'payroll_employee_salary_components'
        ordering = ['order', 'name']
        unique_together = [('salary_config', 'name')]

    def __str__(self):
        return f'{self.salary_config_id} › {self.name}'


class PayrollCycle(models.Model):
    """One record per payroll run."""

    STATUS_DRAFT = 'draft'
    STATUS_ATTENDANCE_PENDING = 'attendance_pending'
    STATUS_ATTENDANCE_APPROVED = 'attendance_approved'
    STATUS_PROCESSING = 'processing'
    STATUS_PAYSLIPS_GENERATED = 'payslips_generated'
    STATUS_QUERY_WINDOW_OPEN = 'query_window_open'
    STATUS_PAID = 'paid'
    STATUS_CLOSED = 'closed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Draft'),
        (STATUS_ATTENDANCE_PENDING, 'Awaiting Attendance Approval'),
        (STATUS_ATTENDANCE_APPROVED, 'Attendance Approved'),
        (STATUS_PROCESSING, 'Processing'),
        (STATUS_PAYSLIPS_GENERATED, 'Payslips Generated'),
        (STATUS_QUERY_WINDOW_OPEN, 'Employee Query Window Open'),
        (STATUS_PAID, 'Paid'),
        (STATUS_CLOSED, 'Closed'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    CANCELLABLE_STATUSES = [
        STATUS_DRAFT,
        STATUS_ATTENDANCE_PENDING,
        STATUS_ATTENDANCE_APPROVED,
        STATUS_PROCESSING,
        STATUS_PAYSLIPS_GENERATED,
        STATUS_QUERY_WINDOW_OPEN,
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle_start = models.DateField()
    cycle_end = models.DateField()
    pay_date = models.DateField()
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_DRAFT)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payroll_cycles_created',
    )
    attendance_approved_by_l1 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payroll_cycles_l1_approved',
    )
    attendance_approved_by_l2 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payroll_cycles_l2_approved',
    )
    attendance_l1_approved_at = models.DateTimeField(null=True, blank=True)
    attendance_l2_approved_at = models.DateTimeField(null=True, blank=True)
    # Set alongside L2 when the HR approver also self-attests their own
    # attendance for the cycle — distinct from attendance_l2_approved_at so
    # reports can tell a self-attestation apart from a third-party review.
    hr_self_approved_at = models.DateTimeField(null=True, blank=True)

    query_window_closes_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    marked_paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payroll_cycles_marked_paid',
    )

    branch = models.ForeignKey(
        'branch.Branch',
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='payroll_cycles',
        help_text='Branch this cycle is scoped to. Null = company-wide (legacy).',
    )

    notes = models.TextField(blank=True)

    # Approvers taken from the Payroll Attendance approval rule when the cycle
    # was created (see services_payroll_approval). Null = no rule applied (cycles
    # created before rules existed, or none configured): the original
    # manager-row workflow applies unchanged.
    approval_config = models.JSONField(null=True, blank=True)

    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payroll_cycles_cancelled',
    )
    cancellation_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_cycles'
        ordering = ['-cycle_start']
        indexes = [
            # Phase 4: `status` has no index at all today, despite being
            # filtered standalone (attendance-approval queue) in addition to
            # the PK-scoped atomic claim/revert updates in ProcessPayrollView.
            models.Index(fields=['status'], name='cycle_status_idx'),
            # Phase 4: the overlapping-cycle guard (on create) and the
            # cycle-covering-a-date lookups both filter by this exact range
            # pair, with no supporting index today.
            models.Index(fields=['cycle_start', 'cycle_end'], name='cycle_start_end_idx'),
        ]

    def __str__(self):
        return f'PayrollCycle {self.cycle_start} → {self.cycle_end} [{self.status}]'


_REF_MONTHS = ('JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC')


def cycle_references(cycles) -> dict:
    """
    {cycle id: readable reference} — display only, computed (never stored; the UUID stays
    the identifier everywhere). Format: <branch code>-<MON>-<YYYY>, e.g. HYD-NOV-2026;
    "ALL" for a company-wide cycle. The month is the salary month = the month of the cycle
    END date, so a custom period such as 26 Oct – 25 Nov is NOV. Several cycles of one
    branch in one salary month are numbered by creation order, cancelled ones included,
    so a reference never changes once shown: SRT-OCT-2026, SRT-OCT-2026-2, …
    One query for any number of cycles.
    """
    from collections import defaultdict
    from django.db.models import Q
    cycles = [c for c in cycles if c is not None]
    if not cycles:
        return {}
    keys = {(c.branch_id, c.cycle_end.year, c.cycle_end.month) for c in cycles}
    query = Q()
    for branch_id, year, month in keys:
        query |= Q(cycle_end__year=year, cycle_end__month=month,
                   **({'branch_id': branch_id} if branch_id else {'branch__isnull': True}))
    seen, refs = defaultdict(int), {}
    for c in (PayrollCycle.objects.filter(query).select_related('branch')
              .order_by('created_at', 'id').only('id', 'branch', 'branch__branch_code', 'cycle_end', 'created_at')):
        key = (c.branch_id, c.cycle_end.year, c.cycle_end.month)
        seen[key] += 1
        code = (c.branch.branch_code if c.branch_id else 'ALL').strip().upper()
        base = f'{code}-{_REF_MONTHS[c.cycle_end.month - 1]}-{c.cycle_end.year}'
        refs[c.pk] = base if seen[key] == 1 else f'{base}-{seen[key]}'
    return refs


def cycle_reference(cycle) -> str:
    return cycle_references([cycle]).get(cycle.pk, '') if cycle is not None else ''


class EmployeePayslip(models.Model):
    """Computed payslip for one employee in one cycle."""

    STATUS_DRAFT = 'draft'
    STATUS_SENT = 'sent'
    STATUS_ACKNOWLEDGED = 'acknowledged'
    STATUS_QUERIED = 'queried'
    STATUS_RESOLVED = 'resolved'
    STATUS_PAID = 'paid'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Draft'),
        (STATUS_SENT, 'Sent to Employee'),
        (STATUS_ACKNOWLEDGED, 'Acknowledged'),
        (STATUS_QUERIED, 'Query Raised'),
        (STATUS_RESOLVED, 'Query Resolved'),
        (STATUS_PAID, 'Paid'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.ForeignKey(
        PayrollCycle,
        on_delete=models.CASCADE,
        related_name='payslips',
    )
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payslips',
    )
    # Structure actually used for this computation (employee override, branch,
    # or global default — whichever cycles.py resolved at the time).
    salary_structure = models.ForeignKey(
        SalaryStructure,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='payslips',
    )

    # CTC snapshot at time of calculation
    annual_ctc = models.DecimalField(max_digits=12, decimal_places=2)
    monthly_ctc = models.DecimalField(max_digits=10, decimal_places=2)

    # Earnings breakdown
    basic = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    hra = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    special_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    other_earnings = models.JSONField(
        default=dict, blank=True,
        help_text='Additional components keyed by component name and amount',
    )
    # Salary components of type "deduction", keyed by name (included in total_deductions).
    other_deductions = models.JSONField(
        default=dict, blank=True,
        help_text='Deduction-type salary components keyed by component name and amount',
    )

    # Reimbursements + bonuses (optional — governed by PayrollSettings toggles)
    reimbursements = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    bonus = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Typed breakdown for bonuses: [{"type": "Annual", "amount": "5000.00", "note": ""}]
    bonus_breakdown = models.JSONField(default=list, blank=True)

    gross_earnings = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # LOP deduction
    total_working_days = models.PositiveSmallIntegerField(default=0)
    lop_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    lop_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # Statutory deductions
    # The wage base PF was actually calculated on for this payslip (after
    # BranchPayrollConfig.pf_wage_basis and the PF ceiling were applied) —
    # stored so ECR generation can reproduce the exact figures used here
    # without re-deriving them from config that may have since changed.
    # Null on payslips computed before this field existed; ECR generation
    # falls back to a best-effort recompute (and validates it) for those.
    pf_wage_base = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    pf_employee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pf_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    esi_employee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    esi_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pt_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    lwf_employee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    lwf_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # One-time adjustments (additions/deductions/arrears) applied before net pay
    adjustments_earning   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    adjustments_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    total_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # Monthly vs earned salary (null / empty on payslips computed before these existed):
    # [{"name", "role", "monthly", "earned", "prorate"}] per earning component.
    earned_components = models.JSONField(default=list, blank=True)
    monthly_gross = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    earned_gross = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Earned components + employer PF / ESI / LWF (excludes reimbursements, one-time
    # bonus, additions and arrears — shown separately).
    earned_ctc = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Amount paid to the employee. Null on older payslips: Net Pay applies (a saved 0 is 0).
    # Final Payable = Net Pay - PA withheld + PA released.
    final_payable = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Performance Allowance withheld from / released into this payslip's Final Payable
    # (null on payslips computed before these existed). Balances are derived from
    # finalised payslips only, so Recompute of a draft never counts an amount twice.
    pa_withheld = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    pa_released = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    # Saved at processing so the payslip keeps its original look and details
    # after later changes. Blank / empty on payslips processed before these
    # existed (the API then falls back to live values).
    template = models.CharField(max_length=20, choices=PAYSLIP_TEMPLATE_CHOICES, blank=True, default='')
    # One-time adjustments behind adjustments_earning/deduction:
    # [{"type": "deduction", "label": "Shoes", "amount": "150.00"}, ...]
    adjustment_items = models.JSONField(default=list, blank=True)
    # Employee/company details as printed: name, code, department,
    # designation, branch, client name, company header. No UAN/ESIC/bank.
    identity_snapshot = models.JSONField(default=dict, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    # Generated on Dispatch (or on first download); private storage, served only through
    # the access-checked payslip PDF endpoint.
    payslip_pdf = models.FileField(upload_to=payslip_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage(),
                                   null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    query_deadline = models.DateTimeField(null=True, blank=True)
    # Who acknowledged the payslip and when: the employee (My Payslips) or the system
    # after the query window closed with no query ('deemed'). Blank on older payslips.
    ACK_SOURCE_EMPLOYEE = 'employee'
    ACK_SOURCE_DEEMED = 'deemed'
    ACK_SOURCE_CHOICES = [(ACK_SOURCE_EMPLOYEE, 'Employee'), (ACK_SOURCE_DEEMED, 'Deemed (no query in the window)')]
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledgement_source = models.CharField(max_length=10, choices=ACK_SOURCE_CHOICES, blank=True, default='')
    paid_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_employee_payslips'
        unique_together = [('cycle', 'employee')]
        ordering = ['-cycle__cycle_start', 'employee__full_name']

    def __str__(self):
        return f'{self.employee.full_name} – {self.cycle.cycle_start}'


class PayrollDaysOverride(models.Model):
    """HR's payroll LOP days for one employee in one cycle, replacing the LOP
    calculated from attendance, leave and late marks (never added to it). Kept
    apart from the payslip so it exists before processing and survives Recompute.
    Attendance records are never changed. Deleting the row = Reset to attendance."""

    ENTERED_LOP = 'lop_days'
    ENTERED_PAY_DAYS = 'pay_days'
    ENTERED_CHOICES = [(ENTERED_LOP, 'LOP days'), (ENTERED_PAY_DAYS, 'Pay days')]
    SOURCE_MANUAL = 'manual'
    SOURCE_IMPORT = 'import'
    SOURCE_CHOICES = [(SOURCE_MANUAL, 'Manual'), (SOURCE_IMPORT, 'Imported')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.ForeignKey(PayrollCycle, on_delete=models.CASCADE, related_name='days_overrides')
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    entered_as = models.CharField(max_length=10, choices=ENTERED_CHOICES)
    # The value HR entered (LOP days or pay days), in half-day steps.
    entered_value = models.DecimalField(max_digits=5, decimal_places=1)
    # LOP days at entry (from the entered value and the eligible days then).
    lop_days = models.DecimalField(max_digits=5, decimal_places=1)
    eligible_days_at_entry = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    attendance_lop_at_entry = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    reason = models.TextField()
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=SOURCE_MANUAL)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_days_overrides'
        unique_together = [('cycle', 'employee')]

    def __str__(self):
        return f'{self.cycle_id} › {self.employee_id}: {self.entered_as} {self.entered_value}'


class PayslipQuery(models.Model):
    """Query raised by an employee against their payslip during the query window."""

    STATUS_OPEN = 'open'
    STATUS_RESOLVED = 'resolved'
    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_RESOLVED, 'Resolved'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payslip = models.ForeignKey(
        EmployeePayslip,
        on_delete=models.CASCADE,
        related_name='queries',
    )
    raised_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payslip_queries_raised',
    )
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payslip_queries_resolved',
    )
    resolution_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_payslip_queries'
        ordering = ['-created_at']

    def __str__(self):
        return f'Query on {self.payslip} by {self.raised_by.full_name} [{self.status}]'


class ManagerAttendanceApproval(models.Model):
    """Per-manager L1 attendance sign-off for a payroll cycle.

    One row per active manager (role.can_manage_team=True) is created when
    the cycle is created. L1 is considered complete only when every row has
    approved_at set. HR/sysadmin can approve directly if no manager rows exist.
    """

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle      = models.ForeignKey(
        PayrollCycle,
        on_delete=models.CASCADE,
        related_name='manager_approvals',
    )
    # Null only on cycles created from an approval rule when no approver could
    # be found (e.g. employees without a reporting manager) — the stage is then
    # blocked until an administrator reassigns it.
    manager    = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name='payroll_attendance_approvals',
    )
    # Employees (User ids as strings) this sign-off covers. Null on rows of
    # cycles without an approval rule: there it is the manager's reportees.
    employee_ids = models.JSONField(null=True, blank=True)
    # Set when an administrator reassigned the row: the original approver.
    reassigned_from = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # Set alongside approved_at when the manager also self-attests their own
    # attendance for the cycle — distinct from approved_at (which covers their
    # team) so reports can tell a self-attestation apart from a peer review.
    self_approved_at = models.DateTimeField(null=True, blank=True)
    note        = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_manager_attendance_approvals'
        unique_together = [('cycle', 'manager')]
        ordering = ['manager__full_name']

    def __str__(self):
        status = 'approved' if self.approved_at else 'pending'
        name = self.manager.full_name if self.manager else 'Unassigned'
        return f'{name} – {self.cycle} [{status}]'


class PayrollAdjustment(models.Model):
    """One-time addition, deduction, or arrear for a specific employee in a payroll month.
    Created by HR before the cycle is processed; picked up automatically during ProcessPayrollView.
    """

    ADDITION  = 'addition'
    DEDUCTION = 'deduction'
    ARREAR    = 'arrear'
    # Release of withheld Performance Allowance: added to Final Payable only (not to
    # gross / Net Pay; its statutory treatment awaits confirmation). Limited to the
    # employee's outstanding balance (services_pa_withholding).
    PA_RELEASE = 'pa_release'
    TYPE_CHOICES = [
        (ADDITION,  'Addition'),
        (DEDUCTION, 'Deduction'),
        (ARREAR,    'Arrear'),
        (PA_RELEASE, 'Performance Allowance release'),
    ]

    id       = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='payroll_adjustments',
    )
    # First day of the target payroll month (e.g. 2026-07-01 for July 2026)
    month      = models.DateField()
    type       = models.CharField(max_length=20, choices=TYPE_CHOICES)
    label      = models.CharField(max_length=200)
    amount     = models.DecimalField(max_digits=10, decimal_places=2)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='created_payroll_adjustments',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_adjustments'
        ordering = ['month', 'employee__full_name', 'type']

    def __str__(self):
        return f'{self.get_type_display()} – {self.employee.full_name} – {self.month} – ₹{self.amount}'


class SalaryTransferBatch(models.Model):
    """
    Dual-confirmation gate for releasing a payroll cycle's salaries for bank
    transfer. "Employee confirmed" means every payslip in the cycle is
    EmployeePayslip.STATUS_ACKNOWLEDGED or STATUS_RESOLVED (see
    ready_for_confirmation() in views/salary_transfer.py) — no outstanding
    STATUS_SENT (never acknowledged) or STATUS_QUERIED (disputed, unresolved)
    payslip anywhere in the cycle. "Employer confirmed" is this row's own
    confirmed_at/confirmed_by, set explicitly by HR, only once the employee
    side is already satisfied.

    Confirming snapshots every employee's CURRENT bank details into
    SalaryTransferItem at that exact moment (see that model's docstring) —
    the whole point being that a bank-detail change after this moment can
    never silently redirect a transfer both sides already signed off on.
    """
    STATUS_PENDING   = 'pending'
    STATUS_CONFIRMED = 'confirmed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_PENDING,   'Pending Confirmation'),
        (STATUS_CONFIRMED, 'Confirmed — Locked for Transfer'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.OneToOneField(
        PayrollCycle,
        on_delete=models.PROTECT,
        related_name='salary_transfer_batch',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)

    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='salary_transfer_batches_confirmed',
    )

    file_generated_at = models.DateTimeField(null=True, blank=True)
    file_generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='salary_transfer_batches_downloaded',
    )

    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='salary_transfer_batches_cancelled',
    )
    cancellation_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_salary_transfer_batches'
        ordering = ['-created_at']

    def __str__(self):
        return f'SalaryTransferBatch for {self.cycle} [{self.status}]'


class SalaryTransferItem(models.Model):
    """
    One employee's locked transfer instruction within a SalaryTransferBatch —
    bank details and amount snapshotted from EmployeeProfile/EmployeePayslip
    at the exact moment of employer confirmation, and never updated again.

    The bank-upload file is generated exclusively from these rows, never
    from live EmployeeProfile data — this is the actual security control:
    once both sides have confirmed, nothing (an account takeover, a
    mis-click, a legitimate-looking support request) can change where this
    specific transfer sends money without it showing up as a mismatch
    against this immutable record.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    batch = models.ForeignKey(
        SalaryTransferBatch,
        on_delete=models.CASCADE,
        related_name='items',
    )
    payslip = models.ForeignKey(
        EmployeePayslip,
        on_delete=models.PROTECT,
        related_name='transfer_items',
    )
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='salary_transfer_items',
    )

    # Locked snapshot — copied once from EmployeeProfile at confirmation time.
    account_holder_name = models.CharField(max_length=150)
    account_number       = EncryptedCharField(max_length=255)
    ifsc_code            = EncryptedCharField(max_length=255)
    bank_name            = models.CharField(max_length=200, blank=True)
    amount               = models.DecimalField(max_digits=10, decimal_places=2)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'payroll_salary_transfer_items'
        unique_together = [('batch', 'payslip')]
        ordering = ['employee__full_name']

    def __str__(self):
        return f'{self.employee.full_name} — ₹{self.amount}'



class PayrollApprovalRule(models.Model):
    """Who approves attendance for payroll (Settings → Approval Rules).

    One company-wide default (branch empty) plus optional per-branch rules. A
    cycle copies the applicable rule when it is created, so later changes
    never affect cycles already under approval.
    """

    L1_REPORTING_MANAGER = 'reporting_manager'
    L1_ROLE = 'role'
    L1_EMPLOYEE = 'employee'
    L1_CHOICES = [
        (L1_REPORTING_MANAGER, 'Reporting manager'),
        (L1_ROLE, 'Role'),
        (L1_EMPLOYEE, 'Specific employee'),
    ]
    CONDITION_ALL = 'all'
    CONDITION_ANY = 'any'
    CONDITION_CHOICES = [
        (CONDITION_ALL, 'All approvers must approve'),
        (CONDITION_ANY, 'Any one approver'),
    ]
    L2_BRANCH_ADMIN = 'branch_admin'
    L2_ROLE = 'role'
    L2_EMPLOYEE = 'employee'
    L2_CHOICES = [
        (L2_BRANCH_ADMIN, 'Branch Admin'),
        (L2_ROLE, 'Role'),
        (L2_EMPLOYEE, 'Specific employee'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # 'company' for the default rule, otherwise the branch id (keeps one rule per scope).
    scope_key = models.CharField(max_length=40, unique=True)
    branch = models.ForeignKey('branch.Branch', on_delete=models.CASCADE, null=True, blank=True,
                               related_name='payroll_approval_rules')
    l1_type = models.CharField(max_length=20, choices=L1_CHOICES, default=L1_REPORTING_MANAGER)
    l1_condition = models.CharField(max_length=10, choices=CONDITION_CHOICES, default=CONDITION_ALL)
    l1_role = models.ForeignKey('accounts.Role', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+')
    l1_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+')
    l2_type = models.CharField(max_length=20, choices=L2_CHOICES, default=L2_BRANCH_ADMIN)
    l2_role = models.ForeignKey('accounts.Role', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+')
    l2_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_approval_rules'

    def __str__(self):
        return f'Payroll approval rule ({self.branch.branch_name if self.branch else "company default"})'


class PayrollAccessScope(models.Model):
    """Branches a user may run payroll for. No row = their own branch only.

    Widens only the payroll branch scope; payroll permissions are still
    required, and it gives no approval rights or other-module access.
    """

    SCOPE_OWN = 'own'
    SCOPE_SELECTED = 'selected'
    SCOPE_ALL = 'all'
    SCOPE_CHOICES = [
        (SCOPE_OWN, 'Own branch only'),
        (SCOPE_SELECTED, 'Selected branches'),
        (SCOPE_ALL, 'All branches'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='payroll_access_scope')
    scope = models.CharField(max_length=10, choices=SCOPE_CHOICES, default=SCOPE_OWN)
    branches = models.ManyToManyField('branch.Branch', blank=True, related_name='+')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_access_scopes'

    def __str__(self):
        return f'{self.user} – payroll {self.scope}'
