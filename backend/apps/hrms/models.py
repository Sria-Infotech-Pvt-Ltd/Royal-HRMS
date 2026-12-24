import uuid
import logging

from django.db import models
from django.db.models.functions import Lower, Upper

from core.storage import (
    AuthenticatedRawMediaCloudinaryStorage,
    expense_receipt_upload_path,
    leave_document_upload_path,
    wfh_document_upload_path,
    separation_document_upload_path,
    separation_request_upload_path,
)

logger = logging.getLogger(__name__)

# ─── Leave constants ──────────────────────────────────────────────────────────

LEAVE_CASUAL    = 'casual'
LEAVE_EARNED    = 'earned'
LEAVE_SICK      = 'sick'
LEAVE_LWP       = 'lwp'
LEAVE_MATERNITY = 'maternity'
LEAVE_PATERNITY = 'paternity'

LEAVE_TYPE_CHOICES = [
    (LEAVE_CASUAL,    'Casual Leave'),
    (LEAVE_EARNED,    'Earned Leave'),
    (LEAVE_SICK,      'Sick Leave'),
    (LEAVE_LWP,       'Leave Without Pay'),
    (LEAVE_MATERNITY, 'Maternity Leave'),
    (LEAVE_PATERNITY, 'Paternity Leave'),
]

# The 6 seeded leave types every company gets by default — never deletable
# (only deactivatable), unlike a custom LeavePolicy an admin created later.
BUILTIN_LEAVE_TYPE_KEYS = {
    LEAVE_CASUAL, LEAVE_EARNED, LEAVE_SICK, LEAVE_LWP, LEAVE_MATERNITY, LEAVE_PATERNITY,
}

DURATION_FULL      = 'full_day'
DURATION_MORNING   = 'half_morning'
DURATION_AFTERNOON = 'half_afternoon'

DURATION_CHOICES = [
    (DURATION_FULL,      'Full Day'),
    (DURATION_MORNING,   'Half Day (Morning)'),
    (DURATION_AFTERNOON, 'Half Day (Afternoon)'),
]

REQ_PENDING    = 'pending'
REQ_L2_PENDING = 'l2_pending'
REQ_APPROVED   = 'approved'
REQ_REJECTED   = 'rejected'
REQ_CANCELLED  = 'cancelled'

REQUEST_STATUS_CHOICES = [
    (REQ_PENDING,    'Pending'),
    (REQ_L2_PENDING, 'L2 Pending'),
    (REQ_APPROVED,   'Approved'),
    (REQ_REJECTED,   'Rejected'),
    (REQ_CANCELLED,  'Cancelled'),
]

APPROVAL_PENDING  = 'pending'
APPROVAL_APPROVED = 'approved'
APPROVAL_REJECTED = 'rejected'

APPROVAL_STATUS_CHOICES = [
    (APPROVAL_PENDING,  'Pending'),
    (APPROVAL_APPROVED, 'Approved'),
    (APPROVAL_REJECTED, 'Rejected'),
]

CATEGORY_TRAVEL    = 'travel'
CATEGORY_MEALS     = 'meals'
CATEGORY_EQUIPMENT = 'equipment'
CATEGORY_OTHER     = 'other'

STATUS_PENDING  = 'pending'
STATUS_APPROVED = 'approved'
STATUS_REJECTED = 'rejected'


class Expense(models.Model):
    CATEGORY_CHOICES = [
        (CATEGORY_TRAVEL,    'Travel'),
        (CATEGORY_MEALS,     'Meals'),
        (CATEGORY_EQUIPMENT, 'Equipment'),
        (CATEGORY_OTHER,     'Other'),
    ]
    STATUS_CHOICES = [
        (STATUS_PENDING,  'Pending'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    id             = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense_number = models.PositiveIntegerField(unique=True, null=True, blank=True, db_index=True)
    employee       = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='expenses',
    )
    branch       = models.ForeignKey(
        'branch.Branch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='expenses',
    )
    title        = models.CharField(max_length=200)
    category     = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    amount       = models.DecimalField(max_digits=10, decimal_places=2)
    expense_date = models.DateField()
    description  = models.TextField(blank=True, default='')
    status       = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    # Set when this expense is paid out via a payroll payslip
    disbursed_in_payslip = models.ForeignKey(
        'payroll.EmployeePayslip',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='disbursed_expenses',
    )
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_expense'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.title} — {self.employee.full_name}'


class ExpenseReceipt(models.Model):
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense    = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name='receipts')
    file       = models.FileField(upload_to=expense_receipt_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage())
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_expense_receipt'

    def __str__(self) -> str:
        return f'Receipt for {self.expense.title}'


# ─── Holiday Calendar ─────────────────────────────────────────────────────────

HOLIDAY_TYPE_CHOICES = [
    ('national', 'National Holiday'),
    ('regional', 'Regional Holiday'),
    ('company',  'Company Holiday'),
]


class Holiday(models.Model):
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name         = models.CharField(max_length=200)
    date         = models.DateField(db_index=True)
    holiday_type = models.CharField(max_length=20, choices=HOLIDAY_TYPE_CHOICES, default='national')
    is_optional  = models.BooleanField(default=False, help_text='Optional/restricted holiday — employee can choose to take it.')
    description  = models.TextField(blank=True, default='')
    branch       = models.ForeignKey(
        'branch.Branch', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='holidays',
        help_text='Leave blank for a company-wide holiday.',
    )
    is_active    = models.BooleanField(default=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_holidays'
        ordering = ['date']

    def __str__(self) -> str:
        return f'{self.name} ({self.date})'


# ─── Leave Policy ─────────────────────────────────────────────────────────────

CARRY_FORWARD_LIMITED   = 'limited'
CARRY_FORWARD_UNLIMITED = 'unlimited'
CARRY_FORWARD_TYPE_CHOICES = [
    (CARRY_FORWARD_LIMITED,   'Limited'),
    (CARRY_FORWARD_UNLIMITED, 'Unlimited'),
]

# How a leave type's entitlement is credited. 'annual' is today's behaviour
# (annual_days up front). 'monthly' marks types managed through Monthly Leave
# Management; Phase A only records it — it does not change any calculation yet.
CREDIT_SCHEDULE_ANNUAL  = 'annual'
CREDIT_SCHEDULE_MONTHLY = 'monthly'
CREDIT_SCHEDULE_CHOICES = [
    (CREDIT_SCHEDULE_ANNUAL,  'Annual'),
    (CREDIT_SCHEDULE_MONTHLY, 'Monthly'),
]

CARRY_FORWARD_AUTO   = 'automatic'
CARRY_FORWARD_MANUAL = 'manual'
CARRY_FORWARD_MODE_CHOICES = [
    (CARRY_FORWARD_AUTO,   'Automatic'),
    (CARRY_FORWARD_MANUAL, 'Manual'),
]

GENDER_CHOICES = [('all', 'All'), ('male', 'Male'), ('female', 'Female')]


class LeavePolicy(models.Model):
    # ── Type & Credit ──
    leave_type             = models.CharField(max_length=50, unique=True)
    leave_type_label       = models.CharField(max_length=100, blank=True, default='')
    annual_days            = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    can_carry_forward         = models.BooleanField(default=False)
    max_carry_forward_days    = models.PositiveIntegerField(default=0)
    carry_forward_type        = models.CharField(max_length=20, choices=CARRY_FORWARD_TYPE_CHOICES, default=CARRY_FORWARD_LIMITED)
    carry_forward_mode        = models.CharField(max_length=20, choices=CARRY_FORWARD_MODE_CHOICES, default=CARRY_FORWARD_AUTO)
    carry_forward_expiry_days = models.PositiveIntegerField(default=0, help_text='Days before carry-forwarded balance expires. 0 = never.')
    # Monthly crediting configuration (separate from the yearly carry-forward above).
    credit_schedule           = models.CharField(max_length=10, choices=CREDIT_SCHEDULE_CHOICES, default=CREDIT_SCHEDULE_ANNUAL)
    monthly_carry_forward     = models.BooleanField(
        default=True,
        help_text='Monthly schedule only: unused monthly credit rolls into the next month; '
                  'when off, unused monthly credit expires at month end.',
    )
    # First day of the month from which the current credit_schedule /
    # monthly_carry_forward apply (set to the 1st of the next month whenever
    # either changes). Earlier months are never recalculated. Null = no
    # monthly rule change recorded yet (no expiry is ever applied).
    monthly_rules_from        = models.DateField(null=True, blank=True)
    policy_note               = models.TextField(blank=True, default='')
    is_active              = models.BooleanField(default=True)

    # ── Leave Application Rules ──
    minimum_leave_duration   = models.DecimalField(max_digits=4, decimal_places=1, default=0.5)
    maximum_leave_duration   = models.PositiveIntegerField(default=0)   # 0 = unlimited
    maximum_consecutive_days = models.PositiveIntegerField(default=0)   # 0 = unlimited
    minimum_notice_period    = models.PositiveIntegerField(default=0)   # days advance
    # Long leave: a request of long_leave_min_days or more needs
    # long_leave_notice_days advance notice (0 = rule off).
    long_leave_min_days      = models.PositiveIntegerField(default=0)
    long_leave_notice_days   = models.PositiveIntegerField(default=0)
    allow_half_day           = models.BooleanField(default=True)
    allow_backdated_leave    = models.BooleanField(default=False)
    maximum_backdated_days   = models.PositiveIntegerField(default=0)   # 0 = unlimited
    allow_future_leave       = models.BooleanField(default=True)
    maximum_future_days      = models.PositiveIntegerField(default=0)   # 0 = unlimited

    # ── Holiday & Week-off Rules ──
    sandwich_leave_enabled   = models.BooleanField(default=False)
    count_holidays_as_leave  = models.BooleanField(default=False)
    count_weekoffs_as_leave  = models.BooleanField(default=False)

    # ── Eligibility Rules ──
    applicable_branches         = models.JSONField(default=list, blank=True)
    applicable_departments      = models.JSONField(default=list, blank=True)
    applicable_designations     = models.JSONField(default=list, blank=True)
    applicable_employment_types = models.JSONField(default=list, blank=True)
    applicable_gender           = models.CharField(max_length=10, choices=GENDER_CHOICES, default='all')
    minimum_service_period      = models.PositiveIntegerField(default=0)  # months

    # ── Documentation Rules ──
    attachment_required            = models.BooleanField(default=False)
    medical_certificate_required   = models.BooleanField(default=False)
    medical_certificate_after_days = models.PositiveIntegerField(default=3)

    # ── Leave Restrictions ──
    allow_negative_balance     = models.BooleanField(default=False)
    convert_to_lop             = models.BooleanField(default=False)
    allow_leave_cancellation   = models.BooleanField(default=True)
    cancellation_allowed_until = models.PositiveIntegerField(default=0)  # days before start

    # ── Additional Rules ──
    allow_probation_leave     = models.BooleanField(default=False)
    allow_notice_period_leave = models.BooleanField(default=False)
    allow_leave_extension     = models.BooleanField(default=False)
    allow_leave_combination   = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_leave_policies'

    def __str__(self) -> str:
        label = self.leave_type_label or dict(LEAVE_TYPE_CHOICES).get(self.leave_type, self.leave_type)
        return f'{label} — {self.annual_days}d/yr'


# ─── Leave Balance ────────────────────────────────────────────────────────────

class LeaveBalance(models.Model):
    id               = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee         = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='leave_balances')
    leave_type       = models.CharField(max_length=20, choices=LEAVE_TYPE_CHOICES)
    year             = models.PositiveIntegerField()
    total_days                = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    used_days                 = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    carried_forward           = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    carry_forward_expiry_date = models.DateField(null=True, blank=True)
    created_at                = models.DateTimeField(auto_now_add=True)
    updated_at                = models.DateTimeField(auto_now=True)

    class Meta:
        db_table      = 'hrms_leave_balances'
        unique_together = ('employee', 'leave_type', 'year')

    def __str__(self) -> str:
        return f'{self.employee.full_name} — {self.leave_type} {self.year}'

    @property
    def available_days(self):
        return self.total_days - self.used_days


# ─── Leave Credit Transaction (append-only history) ──────────────────────────
# Every manual credit change made through apps.hrms.services_leave_credit is
# recorded here; LeaveBalance stays the source of truth. Rows are never
# updated or deleted — a mistake is undone by a compensating reversal row.

CREDIT_TXN_ADJUSTMENT = 'adjustment'
CREDIT_TXN_REVERSAL   = 'reversal'
CREDIT_TXN_MONTHLY    = 'monthly_credit'   # Settings → Leave Management → Monthly Leave Management
CREDIT_TXN_EXPIRY     = 'monthly_expiry'   # unused no-carry monthly credit expired at month end
CREDIT_TXN_TYPE_CHOICES = [
    (CREDIT_TXN_ADJUSTMENT, 'Adjustment'),
    (CREDIT_TXN_REVERSAL,   'Reversal'),
    (CREDIT_TXN_MONTHLY,    'Monthly credit'),
    (CREDIT_TXN_EXPIRY,     'Monthly expiry'),
]


class LeaveCreditTransaction(models.Model):
    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    balance         = models.ForeignKey(LeaveBalance, on_delete=models.CASCADE, related_name='credit_transactions')
    employee        = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='leave_credit_transactions')
    leave_type      = models.CharField(max_length=50)
    year            = models.PositiveIntegerField()
    # Set only on monthly_credit rows: the month (1-12) of `year` the credit is
    # for. A month's credit is the sum of its rows — edits append the difference.
    month           = models.PositiveSmallIntegerField(null=True, blank=True)
    txn_type        = models.CharField(max_length=20, choices=CREDIT_TXN_TYPE_CHOICES)
    amount          = models.DecimalField(max_digits=6, decimal_places=1)  # signed
    total_before    = models.DecimalField(max_digits=6, decimal_places=1)
    total_after     = models.DecimalField(max_digits=6, decimal_places=1)
    reason          = models.TextField()
    reverses        = models.OneToOneField(
        'self', on_delete=models.CASCADE, null=True, blank=True, related_name='reversed_by',
    )
    idempotency_key = models.CharField(max_length=64, unique=True)
    created_by      = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='leave_credit_transactions_made',
    )
    created_by_name = models.CharField(max_length=255, blank=True, default='')
    created_at      = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'hrms_leave_credit_transactions'
        ordering = ['-created_at']
        indexes  = [
            models.Index(fields=['employee', 'year', 'leave_type'], name='leave_credit_emp_year_idx'),
            models.Index(fields=['employee', 'leave_type', 'year', 'month'], name='leave_credit_monthly_idx'),
        ]

    def __str__(self) -> str:
        return f'{self.employee_id} {self.leave_type} {self.year} {self.amount:+}'


# ─── Carry Forward Log ───────────────────────────────────────────────────────

class CarryForwardLog(models.Model):
    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    from_year       = models.PositiveIntegerField()
    to_year         = models.PositiveIntegerField()
    leave_type      = models.CharField(max_length=50, blank=True, default='')
    executed_by     = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='carry_forward_executions',
    )
    process_mode    = models.CharField(max_length=20, default='execute')
    total_processed = models.PositiveIntegerField(default=0)
    total_skipped   = models.PositiveIntegerField(default=0)
    total_failed    = models.PositiveIntegerField(default=0)
    is_completed    = models.BooleanField(default=False)
    notes           = models.TextField(blank=True, default='')
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_carry_forward_logs'
        ordering = ['-created_at']

    def __str__(self) -> str:
        by = self.executed_by.full_name if self.executed_by_id else 'System'
        return f'CarryForward {self.from_year}→{self.to_year} by {by}'


# ─── Separation Request ───────────────────────────────────────────────────────

SEPARATION_RESIGNATION  = 'resignation'
SEPARATION_RETIREMENT   = 'retirement'
SEPARATION_OTHER        = 'other'

SEPARATION_TERMINATION  = 'termination'   # HR-initiated (separation.terminate)
SEPARATION_ABSCONDING   = 'absconding'    # HR-initiated (separation.terminate)
HR_INITIATED_SEPARATION_TYPES = (SEPARATION_TERMINATION, SEPARATION_ABSCONDING)

SEPARATION_TYPE_CHOICES = [
    (SEPARATION_RESIGNATION,  'Resignation'),
    (SEPARATION_RETIREMENT,   'Retirement'),
    (SEPARATION_OTHER,        'Other'),
    (SEPARATION_TERMINATION,  'Termination'),
    (SEPARATION_ABSCONDING,   'Absconding'),
]

SEPARATION_REASON_CHOICES = [
    ('better_career_opportunity', 'Better Career Opportunity'),
    ('personal_reason',           'Personal Reason'),
    ('higher_education',          'Higher Education'),
    ('relocation',                'Relocation'),
    ('compensation',              'Compensation'),
    ('health_family',             'Health / Family'),
    ('disciplinary',              'Disciplinary'),
    ('performance',               'Performance'),
    ('unauthorised_absence',      'Unauthorised Absence'),
    ('other',                     'Other'),
]

SEP_PENDING        = 'pending'         # awaiting the chain's 1st stage (see _resolve_separation_chain)
SEP_STAGE2_PENDING = 'stage2_pending'  # 1st stage approved, awaiting the 2nd (never reached for a 1-stage chain)
SEP_APPROVED       = 'approved'
SEP_REJECTED       = 'rejected'
SEP_CANCELLED      = 'cancelled'
SEP_WITHDRAWN      = 'withdrawn'       # approved, then withdrawn by HR before separation

SEPARATION_STATUS_CHOICES = [
    (SEP_PENDING,        'Pending'),
    (SEP_STAGE2_PENDING, 'Stage 2 Pending'),
    (SEP_APPROVED,       'Approved'),
    (SEP_REJECTED,       'Rejected'),
    (SEP_CANCELLED,      'Cancelled'),
    (SEP_WITHDRAWN,      'Withdrawn'),
]


class SeparationRequest(models.Model):
    id                        = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_number            = models.PositiveIntegerField(unique=True, null=True, blank=True, db_index=True)
    employee                  = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='separation_requests')
    separation_type           = models.CharField(max_length=20, choices=SEPARATION_TYPE_CHOICES)
    reason                    = models.CharField(max_length=30, choices=SEPARATION_REASON_CHOICES)
    request_date              = models.DateField()
    proposed_last_working_day = models.DateField()
    notice_period_days        = models.PositiveIntegerField(default=30)
    comments                  = models.TextField(blank=True, default='')
    document                  = models.FileField(upload_to=separation_request_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage(), null=True, blank=True)
    status                    = models.CharField(max_length=20, choices=SEPARATION_STATUS_CHOICES, default=SEP_PENDING, db_index=True)
    # proposed_last_working_day is the effective last working day. When HR changes it
    # (early release / extension) the first approved date is kept here; every change
    # is in SeparationDateChange.
    original_last_working_day = models.DateField(null=True, blank=True)
    separated_at              = models.DateTimeField(null=True, blank=True)   # set once, when processed
    separated_by              = models.ForeignKey(                            # null = the daily job
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separations_processed',
    )
    withdrawn_at              = models.DateTimeField(null=True, blank=True)
    withdrawn_by              = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separations_withdrawn',
    )
    withdrawal_reason         = models.TextField(blank=True, default='')

    created_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_requests_filed',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_separation_requests'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.employee.full_name} — {self.separation_type} ({self.proposed_last_working_day})'


class SeparationDateChange(models.Model):
    """History of HR changes to an approved request's last working day."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request    = models.ForeignKey(SeparationRequest, on_delete=models.CASCADE, related_name='date_changes')
    old_date   = models.DateField()
    new_date   = models.DateField()
    reason     = models.TextField()
    changed_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_date_changes',
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_separation_date_changes'
        ordering = ['-changed_at']


class SeparationSettings(models.Model):
    """Per-company automatic separation (one row). Off until auto_separation_from is
    set; only separations whose last working day is on/after it are processed
    automatically — earlier ones wait for HR (backlog)."""
    auto_separation_from = models.DateField(null=True, blank=True)
    updated_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_separation_settings'

    @classmethod
    def get(cls) -> 'SeparationSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ─── Separation — Approval Stages ─────────────────────────────────────────────
# Two-stage chain, always in this order:
#   1. HR Approval        — the employee's assigned HR (User.hr); falls back to
#                            any separation.approve holder in the employee's
#                            branch when no HR is assigned (unresolved approver).
#   2. Manager Approval    — the employee's Department.manager — OR, when the
#      / Branch Admin Approval  department has no manager or the employee IS
#                            that department's manager (can't approve their own
#                            exit), escalates to Branch Admin (role.can_manage_branch,
#                            same branch) instead — unresolved approver, any
#                            matching branch admin may act.

SEP_STAGE_HR           = 'hr'
SEP_STAGE_MANAGER      = 'manager'
SEP_STAGE_BRANCH_ADMIN = 'branch_admin'

SEP_STAGE_CHOICES = [
    (SEP_STAGE_HR,           'HR Approval'),
    (SEP_STAGE_MANAGER,      'Manager Approval'),
    (SEP_STAGE_BRANCH_ADMIN, 'Branch Admin Approval'),
]


class SeparationApprovalStage(models.Model):
    id       = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request  = models.ForeignKey(SeparationRequest, on_delete=models.CASCADE, related_name='approval_stages')
    stage    = models.CharField(max_length=20, choices=SEP_STAGE_CHOICES)
    sequence = models.PositiveSmallIntegerField()  # 1, 2 — action order

    # Left null when the stage resolves to a role/branch rather than one
    # specific person (e.g. an unassigned HR, or the branch-admin fallback).
    approver = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_approval_stages',
    )
    status      = models.CharField(max_length=20, choices=APPROVAL_STATUS_CHOICES, default=APPROVAL_PENDING)
    remarks     = models.TextField(blank=True, default='')
    actioned_at = models.DateTimeField(null=True, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table        = 'hrms_separation_approval_stages'
        ordering        = ['request', 'sequence']
        unique_together = ('request', 'sequence')

    def __str__(self) -> str:
        return f'{self.request_id} — {self.stage} ({self.status})'


# ─── Separation — KT / Handover Tasks ─────────────────────────────────────────

class SeparationHandoverTask(models.Model):
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request      = models.ForeignKey(SeparationRequest, on_delete=models.CASCADE, related_name='handover_tasks')
    task         = models.CharField(max_length=200)
    description  = models.TextField(blank=True, default='')
    assigned_to  = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_handover_tasks',
    )
    due_date      = models.DateField(null=True, blank=True)
    is_completed  = models.BooleanField(default=False)
    completed_at  = models.DateTimeField(null=True, blank=True)
    created_by    = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_handover_tasks_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_separation_handover_tasks'
        ordering = ['is_completed', 'due_date', 'created_at']

    def __str__(self) -> str:
        return f'{self.task} ({self.request_id})'


# ─── Separation — Clearances ───────────────────────────────────────────────────
# Fixed set of 4, auto-created alongside the SeparationRequest.

SEP_CLEARANCE_MANAGER = 'manager'
SEP_CLEARANCE_IT       = 'it'
SEP_CLEARANCE_FINANCE  = 'finance'
SEP_CLEARANCE_HR       = 'hr'

SEP_CLEARANCE_TYPE_CHOICES = [
    (SEP_CLEARANCE_MANAGER, 'Manager Clearance'),
    (SEP_CLEARANCE_IT,      'IT Clearance'),
    (SEP_CLEARANCE_FINANCE, 'Finance Clearance'),
    (SEP_CLEARANCE_HR,      'HR Clearance'),
]


class SeparationClearance(models.Model):
    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request         = models.ForeignKey(SeparationRequest, on_delete=models.CASCADE, related_name='clearances')
    clearance_type  = models.CharField(max_length=20, choices=SEP_CLEARANCE_TYPE_CHOICES)
    status          = models.CharField(max_length=20, choices=APPROVAL_STATUS_CHOICES, default=APPROVAL_PENDING)
    cleared_by      = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_clearances_given',
    )
    remarks     = models.TextField(blank=True, default='')
    actioned_at = models.DateTimeField(null=True, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table        = 'hrms_separation_clearances'
        ordering        = ['clearance_type']
        unique_together = ('request', 'clearance_type')

    def __str__(self) -> str:
        return f'{self.request_id} — {self.clearance_type} ({self.status})'


# ─── Separation — Documents ────────────────────────────────────────────────────

SEP_DOC_RESIGNATION_LETTER  = 'resignation_letter'
SEP_DOC_RELIEVING_LETTER    = 'relieving_letter'
SEP_DOC_EXPERIENCE_LETTER   = 'experience_letter'
SEP_DOC_FULL_FINAL_STATEMENT = 'full_final_statement'
SEP_DOC_NDA                  = 'nda'
SEP_DOC_OTHER                = 'other'

SEP_DOCUMENT_TYPE_CHOICES = [
    (SEP_DOC_RESIGNATION_LETTER,   'Resignation Letter'),
    (SEP_DOC_RELIEVING_LETTER,     'Relieving Letter'),
    (SEP_DOC_EXPERIENCE_LETTER,    'Experience Letter'),
    (SEP_DOC_FULL_FINAL_STATEMENT, 'Full & Final Statement'),
    (SEP_DOC_NDA,                  'NDA / Undertaking'),
    (SEP_DOC_OTHER,                'Other'),
]


class SeparationDocument(models.Model):
    id             = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request        = models.ForeignKey(SeparationRequest, on_delete=models.CASCADE, related_name='documents')
    document_type  = models.CharField(max_length=30, choices=SEP_DOCUMENT_TYPE_CHOICES, default=SEP_DOC_OTHER)
    file           = models.FileField(upload_to=separation_document_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage())
    uploaded_by    = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_documents_uploaded',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_separation_documents'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.get_document_type_display()} ({self.request_id})'


# ─── Separation — Activity Log ─────────────────────────────────────────────────

class SeparationActivity(models.Model):
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request    = models.ForeignKey(SeparationRequest, on_delete=models.CASCADE, related_name='activities')
    actor      = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_activities',
    )
    message    = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_separation_activities'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return self.message


# ─── Leave Request ────────────────────────────────────────────────────────────

class LeaveRequest(models.Model):
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee   = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='leave_requests')
    leave_type = models.CharField(max_length=20, choices=LEAVE_TYPE_CHOICES)
    duration   = models.CharField(max_length=20, choices=DURATION_CHOICES, default=DURATION_FULL)
    start_date = models.DateField()
    end_date   = models.DateField()
    total_days = models.DecimalField(max_digits=4, decimal_places=1)
    lop_days   = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    reason     = models.TextField()
    status     = models.CharField(max_length=20, choices=REQUEST_STATUS_CHOICES, default=REQ_PENDING, db_index=True)
    is_lwp     = models.BooleanField(default=False)

    # L1 approval
    l1_approver    = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='l1_leave_approvals',
    )
    l1_status      = models.CharField(max_length=20, choices=APPROVAL_STATUS_CHOICES, null=True, blank=True)
    l1_remarks     = models.TextField(blank=True, default='')
    l1_actioned_at = models.DateTimeField(null=True, blank=True)

    # L2 approval
    l2_approver    = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='l2_leave_approvals',
    )
    l2_status      = models.CharField(max_length=20, choices=APPROVAL_STATUS_CHOICES, null=True, blank=True)
    l2_remarks     = models.TextField(blank=True, default='')
    l2_actioned_at = models.DateTimeField(null=True, blank=True)

    # Handover & contact
    contact_during_leave = models.CharField(max_length=30, blank=True, default='')
    handover_to          = models.CharField(max_length=150, blank=True, default='')
    handover_notes       = models.TextField(blank=True, default='')

    document   = models.FileField(upload_to=leave_document_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage(), null=True, blank=True)

    # Cancelling an APPROVED leave needs approval (apps.hrms.views.leave_cancellation).
    # A pending request is still cancelled directly by the employee.
    CANCELLATION_REQUESTED = 'requested'
    CANCELLATION_APPROVED  = 'approved'
    CANCELLATION_REJECTED  = 'rejected'
    CANCELLATION_CHOICES = [('', 'None'), (CANCELLATION_REQUESTED, 'Cancellation requested'),
                            (CANCELLATION_APPROVED, 'Cancellation approved'),
                            (CANCELLATION_REJECTED, 'Cancellation rejected')]
    cancellation_status       = models.CharField(max_length=12, choices=CANCELLATION_CHOICES, blank=True, default='')
    cancellation_reason       = models.TextField(blank=True, default='')
    cancellation_requested_at = models.DateTimeField(null=True, blank=True)
    cancellation_reviewed_by  = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                                  related_name='+')
    cancellation_reviewed_at  = models.DateTimeField(null=True, blank=True)
    cancellation_remarks      = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_leave_requests'
        ordering = ['-created_at']
        indexes = [
            # Phase 4: matches the dominant repeated query shape across the
            # codebase — the leave-overlap check, absence detection, monthly
            # working-days calc, and manager/HR dashboards all filter by
            # employee + status(__in) + a start_date/end_date range. Today
            # only `employee` (FK auto-index) and `status` (standalone) exist
            # separately, with no composite covering all four together.
            models.Index(
                fields=['employee', 'status', 'start_date', 'end_date'],
                name='leave_emp_status_dates_idx',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.employee.full_name} — {self.leave_type} ({self.start_date})'


def leave_type_usage(leave_type: str) -> dict:
    """
    Whether a leave_type has any existing employee data attached to it, and
    how much — used to decide whether deleting its LeavePolicy is safe.

    LeaveBalance.leave_type and LeaveRequest.leave_type are both plain
    CharFields, not a ForeignKey to LeavePolicy — so deleting a LeavePolicy
    row never cascades to or corrupts either table. But it does orphan them:
    an existing balance/request for that type would be left with no backing
    policy configuration, silently dropping out of allocation/sync (every
    LeaveBalance-creating path filters LeavePolicy.objects.filter(is_active=
    True)) and out of leave-application validation (LeavePolicyCacheService.
    get() would return None for it). That's treated as "in use" and blocking
    deletion, not a safe cascade to implement.
    """
    balance_qs = LeaveBalance.objects.filter(leave_type=leave_type)
    request_qs = LeaveRequest.objects.filter(leave_type=leave_type)
    balance_count = balance_qs.count()
    request_count = request_qs.count()

    employee_ids = set(balance_qs.values_list('employee_id', flat=True))
    employee_ids.update(request_qs.values_list('employee_id', flat=True))

    return {
        'in_use':                  balance_count > 0 or request_count > 0,
        'affected_employee_count': len(employee_ids),
        'leave_balance_count':     balance_count,
        'leave_request_count':     request_count,
    }


# ─── Work From Home Request ────────────────────────────────────────────────────

class WorkFromHomeRequest(models.Model):
    """
    Employee-submitted request to work from a declared location for a date
    range. Approval follows the same L1/L2 chain as LeaveRequest (see
    apps.accounts.services_approval) — deliberately shaped like LeaveRequest
    minus the leave-specific fields (balance, policy, document, handover).

    latitude/longitude are captured via the browser's own Geolocation API at
    submit time, not a typed address — this app has no geocoding integration
    anywhere (Branch geofencing itself is plain manually-entered lat/long,
    see apps/branch/models.py), so there's no existing "address -> coordinates"
    path to reuse, and adding one would be new infrastructure for a feature
    that doesn't need it. The saved point is what a later WFH punch's GPS is
    validated against (services_geofencing.py's wfh strategy), the same way
    an office punch is validated against its Branch's saved point.
    """
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee     = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='wfh_requests')
    start_date   = models.DateField()
    end_date     = models.DateField()
    reason       = models.TextField(blank=True, default='')
    location_label = models.CharField(max_length=150, blank=True, default='')
    latitude     = models.DecimalField(max_digits=9, decimal_places=6)
    longitude    = models.DecimalField(max_digits=9, decimal_places=6)
    status       = models.CharField(max_length=20, choices=REQUEST_STATUS_CHOICES, default=REQ_PENDING, db_index=True)

    # L1 approval
    l1_approver    = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='l1_wfh_approvals',
    )
    l1_status      = models.CharField(max_length=20, choices=APPROVAL_STATUS_CHOICES, null=True, blank=True)
    l1_remarks     = models.TextField(blank=True, default='')
    l1_actioned_at = models.DateTimeField(null=True, blank=True)

    # L2 approval
    l2_approver    = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='l2_wfh_approvals',
    )
    l2_status      = models.CharField(max_length=20, choices=APPROVAL_STATUS_CHOICES, null=True, blank=True)
    l2_remarks     = models.TextField(blank=True, default='')
    l2_actioned_at = models.DateTimeField(null=True, blank=True)

    # WFH for medical reasons must carry supporting proof (policy section 6).
    is_medical          = models.BooleanField(default=False)
    supporting_document = models.FileField(
        upload_to=wfh_document_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage(),
        null=True, blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_wfh_requests'
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['employee', 'status', 'start_date', 'end_date'],
                name='wfh_emp_status_dates_idx',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.employee.full_name} — WFH ({self.start_date} to {self.end_date})'

    @classmethod
    def approved_for(cls, employee, for_date):
        """The approved WFH request (if any) covering this employee on this
        date. Single lookup shared by punch-time geofence validation
        (services_geofencing.py) and day processing (services_attendance.py)
        so both agree on what "today is a WFH day" means."""
        return (
            cls.objects
            .filter(employee=employee, status=REQ_APPROVED, start_date__lte=for_date, end_date__gte=for_date)
            .order_by('-created_at')
            .first()
        )


class WFHDailyReport(models.Model):
    """The employee's end-of-day work report for one WFH day (policy section 7),
    verified by the Senior / Department Head (the request's L1 approver) or HR."""

    REVIEW_PENDING      = 'pending'
    REVIEW_FULL_DAY     = 'full_day'
    REVIEW_HALF_DAY     = 'half_day'
    REVIEW_NOT_ACCEPTED = 'not_accepted'
    REVIEW_CHOICES = [
        (REVIEW_PENDING,      'Pending review'),
        (REVIEW_FULL_DAY,     'Accepted — Full Day'),
        (REVIEW_HALF_DAY,     'Accepted — Half Day'),
        (REVIEW_NOT_ACCEPTED, 'Not accepted'),
    ]

    wfh_request    = models.ForeignKey(WorkFromHomeRequest, on_delete=models.CASCADE, related_name='daily_reports')
    employee       = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='wfh_daily_reports')
    date           = models.DateField()
    completed_work = models.TextField()
    pending_work   = models.TextField(blank=True, default='')
    updates        = models.TextField(blank=True, default='')
    submitted_at   = models.DateTimeField(auto_now_add=True)
    submitted_late = models.BooleanField(default=False, help_text='Submitted after the end of the WFH day.')
    review_status  = models.CharField(max_length=20, choices=REVIEW_CHOICES, default=REVIEW_PENDING, db_index=True)
    reviewed_by    = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    reviewed_at    = models.DateTimeField(null=True, blank=True)
    review_remarks = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'hrms_wfh_daily_reports'
        ordering = ['-date']
        constraints = [models.UniqueConstraint(fields=['employee', 'date'], name='wfh_report_one_per_day')]

    def __str__(self) -> str:
        return f'WFH report {self.employee_id} {self.date}'


# ─── WFH Saved Location ─────────────────────────────────────────────────────────

class WFHSavedLocation(models.Model):
    """
    An employee's own reusable WFH location (e.g. "Home", "Co-working space"),
    so they don't have to re-run the browser's Geolocation API and re-capture
    the same coordinates on every request. Purely a per-employee convenience
    list — has no bearing on WorkFromHomeRequest's own latitude/longitude,
    which is still copied in as plain values at submit time (see
    WorkFromHomeRequest's docstring for why there's no live address/geocoding
    integration to hook into instead).
    """
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee   = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='wfh_saved_locations')
    label      = models.CharField(max_length=100)
    latitude   = models.DecimalField(max_digits=9, decimal_places=6)
    longitude  = models.DecimalField(max_digits=9, decimal_places=6)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table        = 'hrms_wfh_saved_locations'
        ordering        = ['label']
        unique_together = ('employee', 'label')

    def __str__(self) -> str:
        return f'{self.employee.full_name} — {self.label}'



# ─── Projects & Timesheets ('projects' module) ────────────────────────────────
# Projects, who works on them, and daily project-wise timesheets. Hours are for
# project tracking only: nothing here changes attendance, overtime or payroll.

class ProjectSettings(models.Model):
    """Singleton row (pk=1, per company) — the Project ID suffix format and the
    company-wide project sequence. Same pattern as EmployeeCodeSettings."""

    SUFFIX_CHOICES = [(3, '001'), (4, '0001'), (5, '00001')]

    suffix_digits = models.PositiveSmallIntegerField(choices=SUFFIX_CHOICES, default=3)
    # Next number for an automatically generated Project ID. Only ever moves forward:
    # a format change, a manual ID or an archived project never resets or reuses it.
    next_sequence = models.PositiveIntegerField(default=1)
    require_full_hours_to_submit = models.BooleanField(
        default=False, help_text='Timesheets may be submitted only when they cover the expected shift hours.')
    # Logged hours may exceed attendance hours by this much before a justification is needed.
    discrepancy_tolerance_minutes = models.PositiveSmallIntegerField(default=0)
    # How many calendar days back a timesheet may be filled; null = no limit.
    backdate_limit_days = models.PositiveSmallIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')

    class Meta:
        db_table = 'hrms_project_settings'

    @classmethod
    def get(cls) -> 'ProjectSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Project(models.Model):
    STATUS_ACTIVE = 'active'
    STATUS_ON_HOLD = 'on_hold'
    STATUS_COMPLETED = 'completed'
    STATUS_ARCHIVED = 'archived'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'), (STATUS_ON_HOLD, 'Inactive'),
        (STATUS_COMPLETED, 'Completed'), (STATUS_ARCHIVED, 'Archived'),
    ]
    ID_AUTO, ID_MANUAL = 'auto', 'manual'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Unique ignoring case (constraint below); never changes after creation.
    project_code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default='')
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    # A project that is not active takes no new timesheet hours unless this is ticked.
    allow_entries_when_inactive = models.BooleanField(default=False)
    code_mode = models.CharField(max_length=10, default=ID_AUTO,
                                 choices=[(ID_AUTO, 'Auto Suggest'), (ID_MANUAL, 'Manual Entry')])
    sequence_number = models.PositiveIntegerField(null=True, blank=True)   # set for auto IDs only
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_projects'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(Upper('project_code'), name='uniq_project_code_ci'),
        ]

    def __str__(self) -> str:
        return f'{self.project_code} — {self.name}'


class ProjectMember(models.Model):
    """An employee's assignment to a project for a date range. end_date = null means
    open-ended. Ending an assignment sets end_date; rows are kept for history."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name='members')
    employee = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='project_memberships')
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    assigned_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    ended_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_project_members'
        ordering = ['-start_date']
        indexes = [models.Index(fields=['employee', 'start_date'], name='pm_emp_start_idx')]
        constraints = [
            models.UniqueConstraint(fields=['project', 'employee'], condition=models.Q(end_date__isnull=True),
                                    name='uniq_open_project_member'),
        ]

    def covers(self, day) -> bool:
        return self.start_date <= day and (self.end_date is None or self.end_date >= day)


class Timesheet(models.Model):
    """One employee's project hours for one day. The shift and expected minutes are
    copied in on every draft save and frozen at submission, so a later shift change
    never alters a submitted or approved day."""

    STATUS_DRAFT, STATUS_SUBMITTED, STATUS_APPROVED, STATUS_REJECTED = 'draft', 'submitted', 'approved', 'rejected'
    STATUS_RETURNED = 'returned'          # sent back for correction; the employee edits and resubmits
    STATUS_CHOICES = [(STATUS_DRAFT, 'Draft'), (STATUS_SUBMITTED, 'Submitted'),
                      (STATUS_APPROVED, 'Approved'), (STATUS_REJECTED, 'Rejected'),
                      (STATUS_RETURNED, 'Returned for Correction')]
    DAY_WORKING, DAY_HOLIDAY, DAY_WEEKLY_OFF = 'working', 'holiday', 'weekly_off'
    DAY_LEAVE, DAY_HALF_LEAVE = 'leave', 'half_day_leave'
    DAY_CHOICES = [(DAY_WORKING, 'Working day'), (DAY_HOLIDAY, 'Holiday'), (DAY_WEEKLY_OFF, 'Weekly off'),
                   (DAY_LEAVE, 'Full-day leave'), (DAY_HALF_LEAVE, 'Half-day leave')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='timesheets')
    work_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    # Snapshot of the shift that applied on work_date.
    day_type = models.CharField(max_length=20, choices=DAY_CHOICES, default=DAY_WORKING)
    shift_code = models.CharField(max_length=30, blank=True, default='')   # blank = company working hours
    shift_start = models.TimeField(null=True, blank=True)
    shift_end = models.TimeField(null=True, blank=True)
    break_minutes = models.PositiveIntegerField(default=0)
    expected_minutes = models.PositiveIntegerField(default=0)
    total_minutes = models.PositiveIntegerField(default=0)
    additional_minutes = models.PositiveIntegerField(default=0)
    additional_reason = models.TextField(blank=True, default='')
    # Attendance check, saved at submission (see apps.hrms.views.projects.attendance_check).
    attendance_status = models.CharField(max_length=20, blank=True, default='')
    attendance_minutes = models.PositiveIntegerField(null=True, blank=True)
    discrepancy_minutes = models.PositiveIntegerField(default=0)
    discrepancy_reason = models.TextField(blank=True, default='')
    flagged = models.BooleanField(default=False)
    # Reporting manager at submission; null = authorised HR approves.
    approver = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='timesheets_to_approve')
    # Optional second level from the Timesheet approval rule (Settings → Approval Rules).
    # approval_level 1 = waiting for `approver`; 2 = approved at L1, waiting for `l2_approver`.
    # The status stays "submitted" until the final approval.
    l2_approver = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='timesheets_to_approve_l2')
    approval_level = models.PositiveSmallIntegerField(default=1)
    l1_approved_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='+')
    l1_approved_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    actioned_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    actioned_at = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_timesheets'
        ordering = ['-work_date']
        constraints = [models.UniqueConstraint(fields=['employee', 'work_date'], name='uniq_timesheet_per_day')]


class TimesheetEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    timesheet = models.ForeignKey(Timesheet, on_delete=models.CASCADE, related_name='entries')
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name='timesheet_entries')
    # Free-text task within the project; blank on rows saved before tasks existed. One project
    # may appear several times in a day, once per distinct task (case-insensitive).
    task = models.CharField(max_length=150, blank=True, default='')
    minutes = models.PositiveIntegerField()
    description = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'hrms_timesheet_entries'
        constraints = [models.UniqueConstraint('timesheet', 'project', Lower('task'),
                                               name='uniq_timesheet_project_task')]
