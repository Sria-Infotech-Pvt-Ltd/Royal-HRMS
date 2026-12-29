import uuid
from decimal import Decimal
from django.db import models
from django.conf import settings

from core.encrypted_fields import EncryptedCharField


BASIC_PAY_EDITOR_LINE_CODES = (
    '1000', '1010', '1100', '1200', '1300', '1350', '1400',
    '5000', '5010', '5100', '5200',
    '6000', '6100', '6200',
)


def default_basic_pay_visible_lines():
    return list(BASIC_PAY_EDITOR_LINE_CODES)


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
    default_working_days_per_month = models.PositiveSmallIntegerField(
        default=26,
        help_text=(
            'Working days in a month used for an employee payslip when there are no attendance records for the cycle yet. '
            'It used to be a fixed 26 inside the payroll code.'
        ),
    )
    enable_reimbursements = models.BooleanField(default=True)
    enable_bonuses = models.BooleanField(default=True)
    # Payroll committee review of the CALCULATED pay (apps/payroll/services_committee.py): after Calculation, before payslips go to
    # employees. Off by default, so an installation that has not named its committee yet keeps running payroll as before. Only a
    # settings admin may change these two (PayrollSettingsView): a payroll admin could otherwise switch off the check on their own run.
    committee_approval_enabled = models.BooleanField(
        default=False,
        help_text='Calculated payroll must be approved by the payroll committee before payslips are dispatched.',
    )
    # Segregation of duties on the release of money (services_cycle_lock.separate_release_refusal). Off by default so a small team where
    # one person does everything keeps working; a settings admin turns it on (same rule as the committee fields).
    separate_payroll_release_required = models.BooleanField(
        default=False,
        help_text='The person who created or calculated a payroll cannot also confirm its salary transfer or mark it paid.',
    )
    committee_l1_required_approvals = models.PositiveSmallIntegerField(
        default=1,
        help_text='How many committee members must approve a calculated payroll (L1).',
    )
    basic_pay_visible_lines = models.JSONField(
        default=default_basic_pay_visible_lines,
        help_text='Pay breakup rows visible in the employee Basic Pay editor. Hiding a row does not change its calculations.',
    )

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
    # Gratuity provisioning is not otherwise computed anywhere in payroll
    # today (the only existing gratuity figure, SeparationSettlement.gratuity_amount,
    # is a manual one-off entered at separation, not an accrual rate) — this
    # is the monthly gratuity provision the payroll engine accrues on statutory wages (services_ctc_breakdown.py) and
    # the CTC preview shows, following the same configurable-rate convention as eps_rate/edli_rate above.
    gratuity_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=4.81,
        help_text='Employer gratuity provision % of Basic+DA (standard formula: 15/26/12)',
    )

    # NO LONGER USED (Dec 2026): employer contributions are always paid on top of CTC (CTC = gross earnings), as in
    # Frappe HR (services_ctc_breakdown.EMPLOYER_COSTS_ON_TOP). The four columns below are kept so no data is lost;
    # nothing reads them and the API no longer offers them.
    ctc_includes_employer_pf = models.BooleanField(
        default=True, help_text='Employer PF (EPF + EPS) is part of CTC.',
    )
    ctc_includes_employer_esi = models.BooleanField(default=True, help_text='Employer ESI is part of CTC.')
    ctc_includes_gratuity = models.BooleanField(default=True, help_text='The monthly gratuity provision is part of CTC.')
    ctc_includes_edli_admin = models.BooleanField(
        default=False, help_text='EDLI and EPF administration charges are part of CTC.',
    )
    # Rules for the new salary-slip engine (read only by it; the current engine ignores them).
    BASED_ON_LEAVE, BASED_ON_ATTENDANCE = 'leave', 'attendance'
    payroll_based_on = models.CharField(
        max_length=20, choices=[(BASED_ON_LEAVE, 'Leave'), (BASED_ON_ATTENDANCE, 'Attendance')], default=BASED_ON_ATTENDANCE,
    )
    include_holidays_in_total_working_days = models.BooleanField(default=False)
    # The number a day of unpaid time is measured against: a month's pay is divided into this many days, and each day of leave
    # without pay (or absence) takes one of them off. Fixed 26 is how the current payroll counts loss of pay, so it is the default
    # and the shadow comparison matches it; the "calendar days minus holidays" option is the new engine's original basis.
    DIVISOR_FIXED_26, DIVISOR_FIXED_30 = 'fixed_26', 'fixed_30'
    DIVISOR_CALENDAR, DIVISOR_CALENDAR_MINUS_HOLIDAYS = 'calendar_days', 'calendar_minus_holidays'
    payment_days_divisor = models.CharField(
        max_length=24, default=DIVISOR_FIXED_26,
        choices=[
            (DIVISOR_FIXED_26, 'Fixed 26 days'), (DIVISOR_FIXED_30, 'Fixed 30 days'),
            (DIVISOR_CALENDAR, 'Calendar days of the month'), (DIVISOR_CALENDAR_MINUS_HOLIDAYS, 'Calendar days minus holidays'),
        ],
    )
    max_working_hours_against_timesheet = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    daily_wages_fraction_for_half_day = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal('0.50'))
    UNMARKED_AS_PRESENT, UNMARKED_AS_ABSENT = 'present', 'absent'
    unmarked_day_rule = models.CharField(
        max_length=10, choices=[(UNMARKED_AS_PRESENT, 'Count as present'), (UNMARKED_AS_ABSENT, 'Count as absent')],
        default=UNMARKED_AS_PRESENT,
    )
    email_salary_slip_to_employee = models.BooleanField(default=False)
    password_protect_slip_pdf = models.BooleanField(default=False)
    slip_password_pattern = models.CharField(
        max_length=60, blank=True, default='',
        help_text='How the slip PDF password is built, e.g. "{pan_first5}{birth_year}". Used only when password protection is on.',
    )
    # Shadow comparison (new engine vs live payroll): differences at or below this many rupees are not flagged.
    shadow_tolerance = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('1.00'))
    # Which new-engine component code each live payslip column is compared with, e.g. {"basic": "BASIC", "pf_employee": "PF_EE"}.
    # Blank keys fall back to services_shadow_compare.DEFAULT_COMPONENT_MAP.
    shadow_component_map = models.JSONField(default=dict, blank=True)
    # How round() in formulas and per-component rounding treat an exact half: half-up (2.5 -> 3) or half-even (2.5 -> 2).
    formula_rounding = models.CharField(
        max_length=10, default='half_up', choices=[('half_up', 'Half up (2.5 -> 3)'), ('half_even', 'Half even (2.5 -> 2)')],
    )
    ROUND_NONE, ROUND_NEAREST, ROUND_UP, ROUND_DOWN = 'none', 'nearest', 'up', 'down'
    net_pay_rounding = models.CharField(
        max_length=10, default=ROUND_NEAREST,
        choices=[(ROUND_NONE, 'No rounding'), (ROUND_NEAREST, 'Nearest rupee'), (ROUND_UP, 'Round up'), (ROUND_DOWN, 'Round down')],
    )
    # Accounting for the new engine (shadow). When `accounting_enabled`, submitting a payroll entry also posts the accrual journal (and is refused,
    # with the missing accounts listed, when a component in use has no account). Account codes are plain text: they are the codes of whatever
    # ledger the journal is exported to.
    accounting_enabled = models.BooleanField(default=False)
    payroll_payable_account = models.CharField(max_length=40, blank=True)
    bank_account_code = models.CharField(max_length=40, blank=True)
    rounding_account_code = models.CharField(max_length=40, blank=True)
    journal_group_by = models.CharField(max_length=12, default='none', choices=[('none', 'No grouping'), ('department', 'By department'), ('branch', 'By branch')])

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

    # A company rule, not a statutory one: an employee whose full-month gross is at or below this amount has no PT or LWF
    # calculated, neither their own share nor the employer's. PF and ESI are statutory and follow their own ceilings: a
    # company setting cannot waive them (December 2026). 0 (the default) switches it off.
    deduction_free_gross_limit = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        help_text='Full-month gross at or below this: no PT or LWF (employee or employer share). PF and ESI still apply. 0 = off.',
    )

    # Professional Tax
    pt_applicable = models.BooleanField(default=False)
    # JSON: [{"min": 0, "max": 10000, "amount": 0}, {"min": 10001, "max": 15000, "amount": 110}, ...]
    pt_slabs = models.JSONField(default=list, blank=True)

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
            'An employee averaging at or below this daily wage is exempt from their own ESI contribution; the employer share is '
            'still due. The government-notified limit (currently 176 rupees a day), kept here so a change needs no code release.'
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

    def is_deduction_free(self, full_month_gross):
        """True when the salary limit is on and this full-month gross is at or below it: no PT or LWF (PF and ESI apply)."""
        limit = self.deduction_free_gross_limit or 0
        return limit > 0 and full_month_gross <= limit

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
    CALC_PCT_BASIC_DA = 'percentage_of_basic_plus_da'
    CALC_FIXED = 'fixed'
    CALC_BALANCE_CTC = 'balance_to_ctc'
    # Opt-in HRA rule that ignores `value` and instead computes 50% of Basic
    # for employees in a metro branch (Branch.is_metro), 40% otherwise — the
    # standard Income Tax HRA exemption split. A structure that already has
    # its own fixed HRA % (CALC_PCT_BASIC) keeps working unchanged; this is
    # only used when the structure's HRA component is deliberately switched
    # to this calculation type.
    CALC_METRO_HRA = 'metro_hra_of_basic'
    # A fixed yearly amount paid monthly (value / 12).
    CALC_FIXED_ANNUAL = 'fixed_annual'
    # A share of the month's gross earnings (services_ctc_earnings): the whole earnings pool when a component balances
    # earnings to CTC, otherwise the other earnings grossed up.
    CALC_PCT_GROSS = 'percentage_of_gross'
    CALCULATION_TYPE_CHOICES = [
        (CALC_PCT_CTC, '% of CTC'),
        (CALC_PCT_BASIC, '% of Basic'),
        (CALC_PCT_BASIC_DA, '% of Basic + DA'),
        (CALC_FIXED, 'Fixed Amount'),
        (CALC_BALANCE_CTC, 'Balances earnings to CTC'),
        (CALC_METRO_HRA, 'Metro HRA (50%/40% of Basic)'),
        (CALC_FIXED_ANNUAL, 'Fixed Annual Amount'),
        (CALC_PCT_GROSS, '% of Gross'),
    ]

    # How the component counts toward statutory wages (apps/payroll/services_statutory_wages.py). Empty: the usual
    # treatment for its name (HRA, conveyance, ... excluded; everything else part of wages).
    WAGE_TREATMENT_CHOICES = [
        ('wages', 'Part of statutory wages'),
        ('excluded', 'Excluded allowance (counts toward the 50% limit)'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    structure = models.ForeignKey(
        SalaryStructure,
        on_delete=models.CASCADE,
        related_name='components',
    )
    code = models.SlugField(max_length=40, blank=True, null=True)
    name = models.CharField(max_length=100)
    component_type = models.CharField(max_length=20, choices=COMPONENT_TYPE_CHOICES)
    calculation_type = models.CharField(max_length=30, choices=CALCULATION_TYPE_CHOICES)
    value = models.DecimalField(
        max_digits=10, decimal_places=4,
        help_text='Percentage (e.g. 40.00 for 40%) or fixed rupee amount',
    )
    is_taxable = models.BooleanField(default=True)
    wage_treatment = models.CharField(max_length=20, choices=WAGE_TREATMENT_CHOICES, blank=True, default='')
    is_active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_salary_components'
        ordering = ['order', 'name']
        unique_together = [('structure', 'name'), ('structure', 'code')]

    def __str__(self):
        return f'{self.structure.name} › {self.name}'


class SalaryComponentRevision(models.Model):
    """Effective-dated component settings; issued payroll remains a frozen snapshot."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    component = models.ForeignKey(
        SalaryComponent,
        on_delete=models.CASCADE,
        related_name='revisions',
    )
    effective_from = models.DateField()
    configuration = models.JSONField()
    reset_override = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'payroll_salary_component_revisions'
        ordering = ['effective_from', 'created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['component', 'effective_from'],
                name='salary_comp_revision_effective_uniq',
            ),
        ]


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

    PF_INHERIT = 'inherit'
    PF_APPLICABLE = 'applicable'
    PF_EXEMPT = 'exempt'
    PF_APPLICABILITY_CHOICES = [
        (PF_INHERIT, 'Use system default (applicable)'),
        (PF_APPLICABLE, 'Applicable'),
        (PF_EXEMPT, 'Legally exempt establishment'),
    ]
    BASIS_STATUTORY = 'statutory'
    BASIS_HIGHER_WAGES = 'higher_wages'
    PF_BASIS_CHOICES = [
        ('', 'Use system default (statutory capped wages)'),
        (BASIS_STATUTORY, 'Statutory capped wages'),
        (BASIS_HIGHER_WAGES, 'Approved higher wages'),
    ]

    # The override in force today; its dated history is BranchPayrollConfigRevision (payroll uses the revision in force
    # for each period). Empty / null = use the system default, never "zero" or "no".
    pf_applicability = models.CharField(max_length=20, choices=PF_APPLICABILITY_CHOICES, default=PF_INHERIT)
    # Kept in step with pf_applicability (False only for an exempt establishment) for older readers.
    pf_applicable = models.BooleanField(default=True)
    pf_employee_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    pf_employer_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    pf_contribution_basis = models.CharField(max_length=20, choices=PF_BASIS_CHOICES, blank=True, default='')
    pf_wage_ceiling = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Approved higher wages only: cap on the contribution base. Empty = the statutory ceiling in force.',
    )
    # NO LONGER USED (Dec 2026): employer PF is always paid on top of CTC. Kept so no data is lost; nothing reads it.
    employer_pf_in_ctc = models.BooleanField(
        null=True, blank=True, help_text='Employer PF part of CTC. Empty = the company setting (PayrollSettings).',
    )
    pf_effective_from = models.DateField(null=True, blank=True)
    override_reason = models.CharField(max_length=500, blank=True)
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

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_branch_config'

    def __str__(self):
        return f'BranchPayrollConfig – {self.branch.branch_name}'


class EmployeeSalaryConfig(models.Model):
    """Per-employee CTC and optional structure override. Multiple records = history.

    `reason`/`linked_promotion` exist because a CTC revision and a
    promotion (accounts.PromotionRecord) are otherwise two completely
    separate, unlinked records with no way to later tell "was this raise
    because of that promotion" apart from eyeballing whether their dates
    happen to match — which is also just wrong plenty of the time (annual
    increments, market corrections, and promotions-with-no-raise all
    exist). `linked_promotion` is optional and SET_NULL on delete — a
    salary history row must never disappear just because the promotion
    record it references does."""

    REASON_INITIAL            = 'initial'
    REASON_PROMOTION          = 'promotion'
    REASON_INCREMENT          = 'increment'
    REASON_MARKET_CORRECTION  = 'market_correction'
    REASON_CORRECTION         = 'correction'
    REASON_OTHER              = 'other'
    REASON_CHOICES = [
        (REASON_INITIAL,           'Initial basic pay'),
        (REASON_PROMOTION,         'Promotion'),
        (REASON_INCREMENT,         'Annual Increment'),
        (REASON_MARKET_CORRECTION, 'Market Correction'),
        (REASON_CORRECTION,        'Correction'),
        (REASON_OTHER,             'Other'),
    ]
    # Legacy fixed-breakup override keys, kept valid for records saved before
    # the Basic pay dialog became structure-aware. New overrides are keyed by
    # SalaryComponent.id (a structure's components are admin-defined and vary
    # per structure, so there is no fixed key list any more) — see
    # EmployeeSalaryConfigSerializer.validate_earnings_override.
    OVERRIDABLE_EARNINGS = ('basic', 'da', 'hra', 'conv', 'med', 'lta')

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
    reason = models.CharField(max_length=20, choices=REASON_CHOICES, blank=True)
    # Free text for REASON_OTHER (e.g. "Retention counter-offer") — the 4
    # REASON_CHOICES cover the common cases, but "Other" alone with nothing
    # else recorded would be no more useful than leaving reason blank.
    reason_note = models.CharField(max_length=200, blank=True)
    linked_promotion = models.ForeignKey(
        'accounts.PromotionRecord',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='salary_revisions',
        help_text='The specific promotion (if any) this CTC revision was for',
    )
    # Pay-scale details HR records alongside the CTC (the Basic pay dialog). The
    # monthly breakup shown there is DERIVED from annual_ctc + these; only what
    # HR deliberately overrides is stored. The payroll run itself still uses
    # `salary_structure` — these fields describe the record, they do not change it.
    pay_scale_group = models.CharField(max_length=5, blank=True)
    pay_scale_level = models.CharField(max_length=3, blank=True)
    basic_percent = models.PositiveSmallIntegerField(default=40, help_text='Basic as a percentage of monthly CTC')
    # Part of annual_ctc paid as annual / performance pay, not monthly. Payroll pays the fixed part monthly
    # ((annual_ctc - annual_variable_pay) / 12) and never spreads the variable part into monthly take-home pay.
    annual_variable_pay = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    earnings_override = models.JSONField(default=dict, blank=True, help_text='Monthly overrides keyed by SalaryComponent id (or a legacy earning code: basic, da, hra, conv, med, lta)')
    # The employee's latest record (the one the salary screens open). NOT "in force today": which record pays a given
    # month is decided by effective_from alone, see services_salary_timeline.
    is_active = models.BooleanField(default=True)
    # Another record was saved over the same period, so this one is kept as history and never pays anything.
    is_superseded = models.BooleanField(default=False)
    # Added later, for a period in the past, as a correction (not an ordinary salary revision).
    is_historical_correction = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_employee_salary_config'
        ordering = ['-effective_from']
        constraints = [
            # Two records in force from the same day would overlap. Replaced ones are history and may share a date.
            models.UniqueConstraint(
                fields=['employee', 'effective_from'], condition=models.Q(is_superseded=False),
                name='uniq_salary_start_per_employee',
            ),
        ]

    def __str__(self):
        return f'{self.employee.full_name} – ₹{self.annual_ctc}/yr from {self.effective_from}'

    @property
    def monthly_ctc(self):
        return self.annual_ctc / 12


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

    # How the run's pay was calculated (services_payroll_method). Every run created now is attendance free: pay from Salary
    # Setup, no attendance sign-off and no loss of pay. Attendance based marks history (runs calculated with attendance LOP before
    # December 2026), kept as calculated for audit. Set only by the server, never by a request (no `choices=`:
    # scripts/check_no_new_choices.py).
    METHOD_ATTENDANCE_BASED = 'attendance_based'
    METHOD_WITHOUT_ATTENDANCE = 'without_attendance'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle_start = models.DateField()
    cycle_end = models.DateField()
    pay_date = models.DateField()
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    # Rows from before this field existed were calculated with attendance, and migration 0050 recorded that on them; every new
    # run is attendance free (0051).
    payroll_method = models.CharField(max_length=20, default=METHOD_WITHOUT_ATTENDANCE)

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

    # Who last calculated this cycle's payslips (Process or Recalculate). That person, like the cycle's creator, may not approve
    # the payroll as a committee member: whoever prepares the pay cannot also approve it (services_committee.py).
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payroll_cycles_processed',
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    # Set once enough committee members approve the current calculation. Cleared by every recalculation: an approval covers the
    # figures the committee saw, not later ones.
    committee_l1_approved_at = models.DateTimeField(null=True, blank=True)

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

    # Phase 7B Task A — nullable, additive. Linked best-effort by
    # services_pay_calendar.link_historical_cycles() for every PRE-EXISTING
    # cycle (there was no pay-group/calendar concept when they were
    # created); every READ of PayrollCycle elsewhere in the codebase is
    # unaffected since these are optional extra context, not a replacement
    # for cycle_start/cycle_end/pay_date/branch.
    pay_group = models.ForeignKey(
        'payroll.PayGroup', on_delete=models.SET_NULL, null=True, blank=True, related_name='cycles',
    )
    pay_period = models.ForeignKey(
        'payroll.PayPeriod', on_delete=models.SET_NULL, null=True, blank=True, related_name='cycles',
    )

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
    other_deductions = models.JSONField(default=dict, blank=True)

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
    # Monthly TDS estimate — real FY2026-27 slab computation (see
    # apps/payroll/services_income_tax.py), resolved against the employee's
    # EmployeeTaxDeclaration (regime + declared investments) at the time this
    # payslip was computed. Zero on payslips computed before this field
    # existed (never backfilled automatically for real, already-paid cycles —
    # see the backfill note in services_income_tax.py's module docstring).
    income_tax = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # December 2026 calculation engine (services_ctc_breakdown). pf_employer stays the employer's total PF (EPF + EPS).
    vpf_employee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pf_eps_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pf_epf_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    edli_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pf_admin_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    gratuity_provision = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    employer_contributions_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    statutory_wages = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    # Inputs and outputs of the calculation (statutory wages, PF base, rates, ceilings, configuration sources, zero
    # reasons, issues), kept with the payslip so a released payslip shows exactly how it was worked out.
    calculation_details = models.JSONField(default=dict, blank=True)
    calculation_version = models.CharField(max_length=20, blank=True)
    # Set when the CTC, structure or statutory configuration behind an unreleased payslip changed after it was
    # calculated: payroll must be recomputed before payslips are dispatched.
    is_outdated = models.BooleanField(default=False)
    outdated_reason = models.CharField(max_length=200, blank=True)

    # One-time adjustments (additions/deductions/arrears) applied before net pay
    adjustments_earning   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    adjustments_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    total_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    payslip_pdf = models.FileField(upload_to='payslips/', null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    query_deadline = models.DateTimeField(null=True, blank=True)
    # When dispatch skipped this payslip's email because payslip emails were switched off (settings.PAYSLIP_EMAIL_ENABLED): the
    # email was never sent, so the Payslips step shows it as skipped, and it is never sent later (services_payslip_email).
    email_skipped_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_employee_payslips'
        unique_together = [('cycle', 'employee')]
        ordering = ['-cycle__cycle_start', 'employee__full_name']

    def __str__(self):
        return f'{self.employee.full_name} – {self.cycle.cycle_start}'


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
    manager    = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='payroll_attendance_approvals',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # Set alongside approved_at when the manager also self-attests their own
    # attendance for the cycle — distinct from approved_at (which covers their
    # team) so reports can tell a self-attestation apart from a peer review.
    self_approved_at = models.DateTimeField(null=True, blank=True)
    # Set only when a super admin gave this sign-off on the manager's behalf (apps.payroll.attendance_override); empty means
    # the manager signed it themselves. `note` then holds the super admin's reason.
    approved_on_behalf_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
    )
    note        = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_manager_attendance_approvals'
        unique_together = [('cycle', 'manager')]
        ordering = ['manager__full_name']

    def __str__(self):
        status = 'approved' if self.approved_at else 'pending'
        return f'{self.manager.full_name} – {self.cycle} [{status}]'


class PayrollAdjustment(models.Model):
    """One-time addition, deduction, or arrear for a specific employee in a payroll month.
    Created by HR before the cycle is processed; picked up automatically during ProcessPayrollView.
    """

    ADDITION  = 'addition'
    DEDUCTION = 'deduction'
    ARREAR    = 'arrear'
    TYPE_CHOICES = [
        (ADDITION,  'Addition'),
        (DEDUCTION, 'Deduction'),
        (ARREAR,    'Arrear'),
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


# ─── Employee Tax Declaration ───────────────────────────────────────────────────

class EmployeeTaxDeclaration(models.Model):
    """An employee's once-per-financial-year tax regime choice plus declared
    investment amounts (Section 80C/80D/etc, stored as a flexible
    section->amount JSON blob rather than one column per section — the same
    convention LeavePolicy's own applicable_* JSON fields already use in this
    codebase, and section lists change more often than a migration should be
    needed for).

    Deliberately does NOT compute actual income tax (old vs new regime
    slabs, HRA exemption interplay, 80C/80D limits) — that's a payroll-engine
    feature on its own, out of scope here; this only records what the
    employee declared and whether HR has reviewed it. Approval doesn't feed
    into any real payslip computation (no such computation exists yet) — it
    is a review/acknowledgement step, mirroring the effective-dated
    "submit -> HR reviews" shape already used by Promotion/Salary/
    Confirmation, without inventing a new workflow pattern."""

    REGIME_OLD = 'old'
    REGIME_NEW = 'new'
    REGIME_CHOICES = [
        (REGIME_OLD, 'Old Regime'),
        (REGIME_NEW, 'New Regime (115BAC)'),
    ]

    STATUS_DRAFT     = 'draft'
    STATUS_SUBMITTED = 'submitted'
    STATUS_APPROVED  = 'approved'
    STATUS_CHOICES = [
        (STATUS_DRAFT,     'Draft'),
        (STATUS_SUBMITTED, 'Submitted'),
        (STATUS_APPROVED,  'Approved'),
    ]

    id                  = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee            = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='tax_declarations',
    )
    # The calendar year the financial year starts in (e.g. 2026 for FY 2026-27)
    # — same integer-year convention LeaveBalance already uses for its own
    # per-year rows, rather than a free-text "2026-27" string.
    financial_year_start = models.PositiveIntegerField()
    tax_regime          = models.CharField(max_length=10, choices=REGIME_CHOICES, default=REGIME_NEW)
    declared_investments = models.JSONField(default=dict, blank=True)
    status              = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    submitted_at        = models.DateTimeField(null=True, blank=True)
    approved_at         = models.DateTimeField(null=True, blank=True)
    approved_by         = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='tax_declarations_approved',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table        = 'payroll_employee_tax_declarations'
        unique_together = [('employee', 'financial_year_start')]
        ordering        = ['-financial_year_start']

    def __str__(self) -> str:
        return f'{self.employee.full_name} — FY {self.financial_year_start}-{str(self.financial_year_start + 1)[2:]} ({self.tax_regime})'


# Phase 7A Task B — same "new model file, re-exported here" convention Phase
# 6B used for Shift/AttendanceDevice/Geofence in apps.attendance.models.
from apps.payroll.models_pay_component import PayComponent  # noqa: E402,F401
# Phase 7A Task C.
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent  # noqa: E402,F401
# Phase 7A Task D.
from apps.payroll.models_compensation import (  # noqa: E402,F401
    EmployeeCompensation, EmployeeCompensationComponent, EmployeeRecurringComponent,
)
# Phase 7A Task E.
from apps.payroll.models_payslip_line import PayslipLine  # noqa: E402,F401
# Phase 7A Task F.
from apps.payroll.models_statutory_scheme import StatutoryScheme, StatutoryRate  # noqa: E402,F401
# Phase 7A Task G.
from apps.payroll.models_tax_year import TaxRegime, TaxYearConfig, TaxSection  # noqa: E402,F401
# Phase 7A Task H.
from apps.payroll.models_tax_declaration import TaxDeclarationWindow, TaxProofSubmission  # noqa: E402,F401
# Phase 7A Task J.
from apps.payroll.models_shadow_run import PayslipShadowRunResult, PayrollV2Entitlement  # noqa: E402,F401
# Phase 7B Task A.
from apps.payroll.models_pay_calendar import PayrollCalendar, PayPeriod, PayGroup  # noqa: E402,F401
# Phase 7B Task B.
from apps.payroll.models_run import RunStageTemplate, PayrollRun, RunVersion  # noqa: E402,F401
# Phase 7B Task C.
from apps.payroll.models_payroll_check import PayrollCheck, PayrollCheckResult, PayrollHold  # noqa: E402,F401
# Phase 7B Task D.
from apps.payroll.models_reversal import ReversalEntry  # noqa: E402,F401
# Phase 7B Task E.
from apps.payroll.models_arrears import ArrearsRequest, ArrearsLine  # noqa: E402,F401
# Phase 7B Task F.
from apps.payroll.models_loan import LoanType, EmployeeLoan, LoanEmiSchedule  # noqa: E402,F401
# Phase 7B Task G.
from apps.payroll.models_payment_instruction import PaymentInstruction  # noqa: E402,F401
# Phase 7B Task H.
from apps.payroll.models_bank_template import BankFileTemplate, GeneratedBankFile, BankFileDownloadLog  # noqa: E402,F401
# Phase 7B Task I.
from apps.payroll.models_gl_journal import GLMapping, JournalEntry  # noqa: E402,F401
# Phase 7B Task J.
from apps.payroll.models_statutory_file import StatutoryFileTemplate, GeneratedStatutoryFile  # noqa: E402,F401
# Phase 7B Task K.
from apps.payroll.models_payslip_template import PayslipTemplate  # noqa: E402,F401
# Salary Setup: per-employee payroll active / inactive.
from apps.payroll.models_payroll_status import EmployeePayrollStatus  # noqa: E402,F401
# Phase 7B Task O.
from apps.payroll.models_ops_v2 import PayrollOpsV2Entitlement  # noqa: E402,F401

from apps.payroll.models_payroll_period import PayrollPeriod  # noqa: E402,F401
from apps.payroll.models_salary_slip import AdditionalSalary, SalarySlip, SalarySlipLine  # noqa: E402,F401
from apps.payroll.models_payroll_entry import PayrollEntry, PayrollEntryEmployee  # noqa: E402,F401
from apps.payroll.models_tax_previous import PreviousEmployerIncome  # noqa: E402,F401
from apps.payroll.models_opening_balance import OpeningBalance, OpeningBalanceBatch  # noqa: E402,F401
from apps.payroll.models_accounting import PayrollJournal, PayrollJournalLine, SlipBankFile, SlipBankTemplate  # noqa: E402,F401
# Payroll committee (L1) approval of a calculated cycle.
from apps.payroll.models_committee import PayrollCommitteeDecision  # noqa: E402,F401
# Effective-dated company code PF overrides and employee PF settings.
from apps.payroll.models_pf_config import (  # noqa: E402,F401
    BranchPayrollConfigRevision, EmployeePFSettings, EpsWageCeilingRevision,
)
