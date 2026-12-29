import uuid
import logging

from django.db import models

from core.encrypted_fields import EncryptedCharField

from core.storage import (
    AuthenticatedImageKitStorage,
    employee_document_submission_upload_path,
    expense_receipt_upload_path,
    leave_document_upload_path,
    separation_document_upload_path,
    separation_request_upload_path,
)

logger = logging.getLogger(__name__)

# ─── Leave constants ──────────────────────────────────────────────────────────

LEAVE_CASUAL      = 'casual'
LEAVE_EARNED      = 'earned'
LEAVE_SICK        = 'sick'
LEAVE_LWP         = 'lwp'
LEAVE_MATERNITY   = 'maternity'
LEAVE_PATERNITY   = 'paternity'
LEAVE_BEREAVEMENT = 'bereavement'
LEAVE_COMP_OFF    = 'comp_off'

LEAVE_TYPE_CHOICES = [
    (LEAVE_CASUAL,      'Casual Leave'),
    (LEAVE_EARNED,      'Earned Leave'),
    (LEAVE_SICK,        'Sick Leave'),
    (LEAVE_LWP,         'Leave Without Pay'),
    (LEAVE_MATERNITY,   'Maternity Leave'),
    (LEAVE_PATERNITY,   'Paternity Leave'),
    (LEAVE_BEREAVEMENT, 'Bereavement Leave'),
    (LEAVE_COMP_OFF,    'Compensatory Off'),
]

_LEAVE_TYPE_LABELS = dict(LEAVE_TYPE_CHOICES)


def leave_type_display_label(leave_type_code: str, leave_type_ref) -> str:
    """Shared resolver for LeaveRequest/LeaveBalance's `get_leave_type_display()`
    — `leave_type` stopped being a `choices=` field in Phase 6A (widened to a
    plain CharField so an admin-created LeavePolicy isn't limited to the 8
    built-in codes), which silently broke Django's auto-generated
    `get_FOO_display()` for every one of its several call sites across this
    codebase (serializers, leave_stats_calendar, voice_commands, this dashboard
    module) — none of them were updated at the time, a real regression this
    fixes at the source rather than patching each call site separately.
    Prefers the real `LeaveType.name` (Phase 6A's own label source) when a row
    has been linked to one; falls back to the legacy static label map for
    older rows that predate `leave_type_ref` being populated."""
    if leave_type_ref is not None:
        return leave_type_ref.name
    return _LEAVE_TYPE_LABELS.get(leave_type_code, leave_type_code)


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
    # The approver's reason or note, saved with the approve / reject decision (a reason is required to reject).
    remarks      = models.TextField(blank=True, default='')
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
    file       = models.FileField(upload_to=expense_receipt_upload_path, storage=AuthenticatedImageKitStorage())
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

CARRY_FORWARD_AUTO   = 'automatic'
CARRY_FORWARD_MANUAL = 'manual'
CARRY_FORWARD_MODE_CHOICES = [
    (CARRY_FORWARD_AUTO,   'Automatic'),
    (CARRY_FORWARD_MANUAL, 'Manual'),
]

GENDER_CHOICES = [('all', 'All'), ('male', 'Male'), ('female', 'Female')]

GRANT_ANNUAL     = 'annual'
GRANT_ON_REQUEST = 'on_request'
GRANT_MODE_CHOICES = [
    (GRANT_ANNUAL,     'Credited to every eligible employee each year'),
    (GRANT_ON_REQUEST, 'Granted per case when an eligible employee applies (maternity, paternity)'),
]

ACCRUAL_ANNUAL  = 'annual'
ACCRUAL_MONTHLY = 'monthly'
ACCRUAL_FREQUENCY_CHOICES = [
    (ACCRUAL_ANNUAL,  'Annual (lump sum on Jan 1)'),
    (ACCRUAL_MONTHLY, 'Monthly (1/12th credited each month)'),
]


class LeavePolicy(models.Model):
    # ── Type & Credit ──
    leave_type             = models.CharField(max_length=50, unique=True)
    leave_type_label       = models.CharField(max_length=100, blank=True, default='')
    annual_days            = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    # 'annual' (default) preserves every existing policy's current behavior —
    # the whole annual_days amount is credited once, on Jan 1, by
    # reset_annual_leave_balances. 'monthly' opts a policy into
    # accrue_monthly_leave_balances instead, which tops up 1/12th of
    # annual_days each month rather than the annual task's lump sum — see
    # that task's own docstring (apps/hrms/tasks.py) for how the two stay
    # mutually exclusive per policy.
    accrual_frequency      = models.CharField(max_length=10, choices=ACCRUAL_FREQUENCY_CHOICES, default=ACCRUAL_ANNUAL)
    # 'on_request': never credited by the yearly / monthly / joining jobs; the balance is created when an eligible employee applies
    # (see services_leave_event.py). annual_days is then the entitlement for one case.
    grant_mode             = models.CharField(max_length=12, choices=GRANT_MODE_CHOICES, default=GRANT_ANNUAL)
    can_carry_forward         = models.BooleanField(default=False)
    max_carry_forward_days    = models.PositiveIntegerField(default=0)
    carry_forward_type        = models.CharField(max_length=20, choices=CARRY_FORWARD_TYPE_CHOICES, default=CARRY_FORWARD_LIMITED)
    carry_forward_mode        = models.CharField(max_length=20, choices=CARRY_FORWARD_MODE_CHOICES, default=CARRY_FORWARD_AUTO)
    carry_forward_expiry_days = models.PositiveIntegerField(default=0, help_text='Days before carry-forwarded balance expires. 0 = never.')
    policy_note               = models.TextField(blank=True, default='')
    is_active              = models.BooleanField(default=True)

    # ── Leave Application Rules ──
    minimum_leave_duration   = models.DecimalField(max_digits=4, decimal_places=1, default=0.5)
    maximum_leave_duration   = models.PositiveIntegerField(default=0)   # 0 = unlimited
    maximum_consecutive_days = models.PositiveIntegerField(default=0)   # 0 = unlimited
    minimum_notice_period    = models.PositiveIntegerField(default=0)   # days advance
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
    # Phase 6A Task A.3 — widened from CharField(20, choices=LEAVE_TYPE_CHOICES)
    # to match LeavePolicy.leave_type's own CharField(50), no choices. The old
    # 20-char/8-fixed-code constraint meant an admin-created LeavePolicy whose
    # key wasn't one of the 8 built-ins could never get a LeaveBalance row —
    # this is the actual defect fix. Existing values are untouched (all 8
    # legacy codes fit within 50 chars). leave_type_ref below is the new,
    # preferred FK; this CharField stays as the compatibility column.
    leave_type       = models.CharField(max_length=50)
    leave_type_ref   = models.ForeignKey(
        'hrms.LeaveType', on_delete=models.PROTECT, null=True, blank=True, related_name='balances',
    )
    year             = models.PositiveIntegerField()
    total_days                = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    used_days                 = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    carried_forward           = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    carry_forward_expiry_date = models.DateField(null=True, blank=True)
    # Set by accrue_monthly_leave_balances each time it credits this row —
    # guards against crediting the same employee/policy/month twice if that
    # task fires more than once in a month (retry, manual re-trigger).
    # Irrelevant to annual-frequency policies, which never touch this field.
    last_monthly_accrual      = models.DateField(null=True, blank=True)
    created_at                = models.DateTimeField(auto_now_add=True)
    updated_at                = models.DateTimeField(auto_now=True)

    class Meta:
        db_table      = 'hrms_leave_balances'
        unique_together = ('employee', 'leave_type', 'year')

    def __str__(self) -> str:
        return f'{self.employee.full_name} — {self.leave_type} {self.year}'

    def get_leave_type_display(self) -> str:
        return leave_type_display_label(self.leave_type, self.leave_type_ref)

    @property
    def available_days(self):
        return self.total_days - self.used_days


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

SEPARATION_RESIGNATION     = 'resignation'
SEPARATION_RETIREMENT      = 'retirement'
SEPARATION_TERMINATION     = 'termination'
SEPARATION_LAYOFF          = 'layoff'
SEPARATION_END_OF_CONTRACT = 'end_of_contract'
SEPARATION_ABSCONDING      = 'absconding'
SEPARATION_DEATH           = 'death'
SEPARATION_OTHER           = 'other'

SEPARATION_TYPE_CHOICES = [
    (SEPARATION_RESIGNATION,     'Resignation'),
    (SEPARATION_RETIREMENT,      'Retirement'),
    (SEPARATION_TERMINATION,     'Termination'),
    (SEPARATION_LAYOFF,          'Layoff / Redundancy'),
    (SEPARATION_END_OF_CONTRACT, 'End of Contract'),
    (SEPARATION_ABSCONDING,      'Absconding'),
    (SEPARATION_DEATH,           'Death'),
    (SEPARATION_OTHER,           'Other'),
]

# Types an employee may file against themselves (Request Separation with no
# "Employee" picker — see SeparationTypeListView). Termination/Layoff/
# End of Contract/Absconding/Death are all HR-initiated by nature — an
# employee choosing one of these "for themselves" wouldn't make sense (and
# for Absconding/Death, the employee obviously isn't the one filing at
# all) — so only these three are offered when filing for yourself. HR/Admin
# (the same permission the "Employee" picker itself is gated on) still see
# every type, for either themselves or someone else.
SEPARATION_SELF_SERVICE_TYPES = {SEPARATION_RESIGNATION, SEPARATION_RETIREMENT, SEPARATION_OTHER}

SEPARATION_REASON_CHOICES = [
    ('better_career_opportunity', 'Better Career Opportunity'),
    ('personal_reason',           'Personal Reason'),
    ('higher_education',          'Higher Education'),
    ('relocation',                'Relocation'),
    ('compensation',              'Compensation'),
    ('health_family',             'Health / Family'),
    ('other',                     'Other'),
]

# Which fields actually apply to each separation type — Reason and Notice
# Period were being asked for unconditionally regardless of type, which
# made no sense for e.g. Retirement (there's no "reason" beyond retiring
# itself) or Absconding/Death (nobody filing on the employee's behalf would
# even know a reason, and no notice was ever given). SeparationTypeListView
# exposes both flags per type so the form can show/require only what's
# actually relevant once a type is picked, instead of one fixed field set
# for every type.
SEPARATION_REASON_APPLICABLE_TYPES = {
    SEPARATION_RESIGNATION, SEPARATION_TERMINATION, SEPARATION_LAYOFF, SEPARATION_OTHER,
}
SEPARATION_NOTICE_PERIOD_APPLICABLE_TYPES = {
    SEPARATION_RESIGNATION, SEPARATION_RETIREMENT, SEPARATION_LAYOFF, SEPARATION_OTHER,
}

SEP_PENDING        = 'pending'         # awaiting the chain's 1st stage (see _resolve_separation_chain)
SEP_STAGE2_PENDING = 'stage2_pending'  # 1st stage approved, awaiting the 2nd (never reached for a 1-stage chain)
SEP_APPROVED       = 'approved'
SEP_REJECTED       = 'rejected'
SEP_CANCELLED      = 'cancelled'

SEPARATION_STATUS_CHOICES = [
    (SEP_PENDING,        'Pending'),
    (SEP_STAGE2_PENDING, 'Stage 2 Pending'),
    (SEP_APPROVED,       'Approved'),
    (SEP_REJECTED,       'Rejected'),
    (SEP_CANCELLED,      'Cancelled'),
]


class SeparationRequestNumberSequence(models.Model):
    """One singleton row holding the last SEP-N number ever issued.

    UAT-018 — request_number used to be derived as Max(existing rows)+1,
    which silently reused a number once the row holding it was gone (the
    list view's "Reject" action used to hard-delete; see views/separation.py).
    A real HR deletion (the correctly-scoped admin cleanup action that
    remains after that fix) would still trigger the same reuse through
    Max(), since Max() only ever sees rows that currently exist. Tracking
    the last-issued number in its own row — never decremented, independent
    of whether any particular SeparationRequest still exists — is what
    actually guarantees "never reuse" rather than "usually doesn't reuse"."""
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'hrms_separation_request_number_sequence'

    def __str__(self):
        return f'Last SEP number: {self.last_number}'

    @classmethod
    def next_number(cls) -> int:
        """Must be called inside a transaction.atomic() block — the caller
        (SeparationRequestListCreateView.post) already wraps request
        creation in one. select_for_update() serializes concurrent callers
        so two simultaneous requests can never be handed the same number."""
        row, _created = cls.objects.select_for_update().get_or_create(
            id='00000000-0000-0000-0000-000000000001',
        )
        row.last_number += 1
        row.save(update_fields=['last_number'])
        return row.last_number


class SeparationRequest(models.Model):
    id                        = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_number            = models.PositiveIntegerField(unique=True, null=True, blank=True, db_index=True)
    employee                  = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='separation_requests')
    separation_type           = models.CharField(max_length=20, choices=SEPARATION_TYPE_CHOICES)
    # blank=True — required only for the separation types where a reason is
    # actually applicable (see SEPARATION_REASON_APPLICABLE_TYPES); enforced
    # in SeparationRequestCreateSerializer.validate(), not here, since that
    # requiredness depends on separation_type.
    reason                    = models.CharField(max_length=30, choices=SEPARATION_REASON_CHOICES, blank=True)
    # Free text for reason='other' — "Other" alone explains nothing; required
    # whenever reason is 'other' (see SeparationRequestCreateSerializer.validate()).
    reason_note               = models.CharField(max_length=200, blank=True)
    request_date              = models.DateField()
    proposed_last_working_day = models.DateField()
    notice_period_days        = models.PositiveIntegerField(default=30)
    comments                  = models.TextField(blank=True, default='')
    document                  = models.FileField(upload_to=separation_request_upload_path, storage=AuthenticatedImageKitStorage(), null=True, blank=True)
    status                    = models.CharField(max_length=20, choices=SEPARATION_STATUS_CHOICES, default=SEP_PENDING, db_index=True)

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


# ─── Separation — Approval Stages ─────────────────────────────────────────────
# Two-stage chain, always in this order:
#   1. HR Approval        — the employee's assigned HR (User.hr); falls back to
#                            any separation.approve holder in the employee's
#                            branch when no HR is assigned (unresolved approver).
#   2. Manager Approval    — the employee's Org Unit chief (nearest chief in
#      / Branch Admin Approval  their unit chain — see
#                            services_approval.resolve_employee_org_unit_chief)
#                            — OR, when no chief resolves or the employee IS
#                            that chief (can't approve their own exit),
#                            escalates to Branch Admin (role.can_manage_branch,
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
    file           = models.FileField(upload_to=separation_document_upload_path, storage=AuthenticatedImageKitStorage())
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


# ─── Separation — Settlement (Full & Final) ────────────────────────────────────

SEP_SETTLEMENT_DRAFT     = 'draft'
SEP_SETTLEMENT_FINALIZED = 'finalized'

SEP_SETTLEMENT_STATUS_CHOICES = [
    (SEP_SETTLEMENT_DRAFT,     'Draft'),
    (SEP_SETTLEMENT_FINALIZED, 'Finalized'),
]


class SeparationSettlement(models.Model):
    """Full & Final settlement for one separation.

    Pro-rated final salary, leave encashment, and notice-period shortfall
    recovery are computed from existing payroll/leave data (see
    services_settlement.compute_draft()) — real starting estimates, not
    final figures, exactly matching how this actually works at real
    companies: Payroll computes a draft, then reviews/adjusts it before
    anyone gets paid (see that module's own docstring for the calculation
    and its documented simplifications).

    Gratuity, statutory bonus, reimbursements, advance recovery, TDS, and
    any other one-off adjustment are always HR/Finance-entered by hand —
    each involves real legal/policy judgment (gratuity eligibility under
    the Payment of Gratuity Act, the applicable bonus scheme, tax slab) that
    this system has no reliable way to get right automatically, and getting
    it wrong here is a compliance problem, not just a display bug.

    One-to-one with SeparationRequest — a separation has at most one
    settlement, recomputed (while still draft) every time compute_draft()
    runs; manual fields are preserved across recomputes."""

    id      = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.OneToOneField(SeparationRequest, on_delete=models.CASCADE, related_name='settlement')

    # ── Computed — system-derived, still HR-editable before finalizing ─────
    pro_rata_salary               = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    leave_encashment_days         = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    leave_encashment_amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notice_period_required_days   = models.PositiveIntegerField(default=0)
    notice_period_served_days     = models.PositiveIntegerField(default=0)
    notice_period_shortfall_days  = models.PositiveIntegerField(default=0)
    notice_period_recovery_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # ── Manual entry — HR/Finance judgment calls, never auto-computed ───────
    gratuity_amount          = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    statutory_bonus_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    reimbursements_amount    = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    advances_recovery_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tds_amount               = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # UAT-017 — the settlement had no field at all for statutory PF/PT
    # recovery, so Finance had nowhere to record them in a Full & Final.
    pf_recovery_amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pt_recovery_amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Can be positive or negative — anything the above line items don't cover.
    other_adjustment_amount  = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    other_adjustment_note    = models.CharField(max_length=200, blank=True)

    net_payable_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # A negative net payable means the employee owes the company. That is only valid when HR says so on purpose.
    is_recovery = models.BooleanField(default=False)

    status       = models.CharField(max_length=20, choices=SEP_SETTLEMENT_STATUS_CHOICES, default=SEP_SETTLEMENT_DRAFT)
    finalized_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='separation_settlements_finalized',
    )
    finalized_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_separation_settlements'

    def __str__(self) -> str:
        return f'Settlement for {self.request_id} — ₹{self.net_payable_amount} ({self.status})'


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
    # Phase 6A Task A.3 — same widening as LeaveBalance.leave_type above.
    leave_type = models.CharField(max_length=50)
    leave_type_ref = models.ForeignKey(
        'hrms.LeaveType', on_delete=models.PROTECT, null=True, blank=True, related_name='requests',
    )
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

    document   = models.FileField(upload_to=leave_document_upload_path, storage=AuthenticatedImageKitStorage(), null=True, blank=True)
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

    def get_leave_type_display(self) -> str:
        return leave_type_display_label(self.leave_type, self.leave_type_ref)


# ─── Work From Home Request ────────────────────────────────────────────────────

WFH_SOURCE_GPS     = 'gps'
WFH_SOURCE_ADDRESS = 'address'
WFH_LOCATION_SOURCE_CHOICES = [
    (WFH_SOURCE_GPS,     'GPS'),
    (WFH_SOURCE_ADDRESS, 'Address'),
]

class WorkFromHomeRequest(models.Model):
    """
    Employee-submitted request to work from a declared location for a date
    range. Approval follows the same L1/L2 chain as LeaveRequest (see
    apps.accounts.services_approval) — deliberately shaped like LeaveRequest
    minus the leave-specific fields (balance, policy, document, handover).

    latitude/longitude are captured via the browser's own Geolocation API at
    submit time (location_source='gps'), or looked up by the browser from a
    typed address (location_source='address', approximate — the lookup happens
    in the frontend, the server never geocodes). The saved point is what a later WFH punch's GPS is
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
    # How the point was obtained: captured on the device (gps) or looked up from a typed address (address, approximate).
    location_source = models.CharField(max_length=10, choices=WFH_LOCATION_SOURCE_CHOICES, default=WFH_SOURCE_GPS)
    # True (the default): a punch on these days must be near the location above. An approver can switch it off for someone who
    # moves around during the approved days (see services_geofencing._validate_wfh); face verification still applies.
    enforce_location = models.BooleanField(default=True)
    location_unlocked_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='wfh_locations_unlocked',
    )
    location_unlocked_at = models.DateTimeField(null=True, blank=True)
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
    location_source = models.CharField(max_length=10, choices=WFH_LOCATION_SOURCE_CHOICES, default=WFH_SOURCE_GPS)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table        = 'hrms_wfh_saved_locations'
        ordering        = ['label']
        unique_together = ('employee', 'label')

    def __str__(self) -> str:
        return f'{self.employee.full_name} — {self.label}'


# ─── HR Help (support requests) ────────────────────────────────────────────────

HR_HELP_TOPIC_CHOICES = [
    ('payroll_query',    'Payroll query'),
    ('leave_query',      'Leave query'),
    ('attendance_query', 'Attendance query'),
    ('document_request', 'Document request'),
    ('policy_question',  'Policy question'),
    # Submitted only from ESS -> Policies & Assets -> "Request an asset" — an
    # employee asking for a NEW asset to be issued, distinct from the read-only
    # CompanyAsset records (accounts.models.CompanyAsset) of what has already
    # been issued. Reuses this generic support-request model rather than a new
    # dedicated one, same as every other HR help topic.
    ('asset_request',    'Asset request'),
    # Submitted from ESS -> My Profile -> "Request profile correction" — a
    # change to an already-onboarded employee's own record (contact,
    # address, personal details), distinct from the onboarding-time edit
    # flow. Reuses this generic support-request model rather than a new
    # dedicated one, same as asset_request above.
    ('profile_correction', 'Profile correction'),
    # Submitted from ESS -> Growth -> "Request feedback" — an employee asking
    # a manager or colleague for focused feedback outside the formal review
    # cycle. Peer-to-peer feedback has no dedicated model/workflow of its own
    # (see apps/performance/models.py's own scope notes); this reuses the
    # generic support-request model exactly like asset_request/profile_correction
    # above rather than building a separate feedback-request subsystem.
    ('feedback_request', 'Feedback request'),
    ('other',            'Other'),
]

HR_HELP_PRIORITY_CHOICES = [
    ('low',    'Low'),
    ('normal', 'Normal'),
    ('high',   'High'),
]

HR_HELP_OPEN        = 'open'
HR_HELP_IN_PROGRESS = 'in_progress'
HR_HELP_RESOLVED    = 'resolved'
HR_HELP_STATUS_CHOICES = [
    (HR_HELP_OPEN,        'Open'),
    (HR_HELP_IN_PROGRESS, 'In Progress'),
    (HR_HELP_RESOLVED,    'Resolved'),
]


class HRHelpRequest(models.Model):
    """A confidential employee -> HR support request (e.g. "Payroll query").
    Deliberately simple — no receipts/attachments, no approval workflow, no
    branch/manager scoping like Expense/Leave — just topic + priority +
    message in, status + an optional response note out. Visible to the
    submitter and to hr_help.respond holders only (never to a reporting
    manager, unlike Expense/Leave — this is meant to stay a private line to
    HR, matching the mockup's own "Confidentiality: Restricted to assigned
    HR team" framing)."""
    id             = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_number = models.PositiveIntegerField(unique=True, null=True, blank=True, db_index=True)
    submitted_by   = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='hr_help_requests')
    topic          = models.CharField(max_length=30, choices=HR_HELP_TOPIC_CHOICES)
    priority       = models.CharField(max_length=10, choices=HR_HELP_PRIORITY_CHOICES, default='normal')
    message        = models.TextField()
    status         = models.CharField(max_length=20, choices=HR_HELP_STATUS_CHOICES, default=HR_HELP_OPEN, db_index=True)
    assigned_to    = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_hr_help_requests',
    )
    response       = models.TextField(blank=True, default='')
    resolved_at    = models.DateTimeField(null=True, blank=True)
    # A profile correction that carries a new value HR can apply in one step (see services_profile_change.py). change_field is the
    # key of the profile field; empty for every other ticket. change_decision is '' until HR approves ('applied') or declines.
    change_field      = models.CharField(max_length=40, blank=True, default='')
    change_old_value  = models.TextField(blank=True, default='')
    # Encrypted at rest: while a request waits, this can hold a bank account number. Sized for ciphertext (profile fields allow 500 characters).
    change_new_value  = EncryptedCharField(max_length=1500, blank=True, default='')
    change_decision   = models.CharField(max_length=10, blank=True, default='')
    change_applied_at = models.DateTimeField(null=True, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_hr_help_requests'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'HR Help #{self.request_number or self.id} — {self.get_topic_display()}'


# ─── Employee document submission (ESS -> Documents) ─────────────────────────
# Deliberately separate from the org-wide Document Center (apps.accounts:
# DocumentListCreateView) — that model is a shared policies/forms/templates
# repository with real file upload/preview/delete. This is a much smaller,
# self-service "submit a document of mine for HR to verify" record. Per the
# ESS Documents screen. The uploaded file is kept in private (signed-URL only)
# storage so the employee can view it again; rows created before the file was
# stored have no file, only the picked filename.

EMP_DOC_IDENTITY   = 'identity'
EMP_DOC_EDUCATION  = 'education'
EMP_DOC_EMPLOYMENT = 'employment'
EMP_DOC_TAX_PROOF  = 'tax_proof'
EMP_DOC_BENEFITS   = 'benefits'
EMP_DOC_OTHER      = 'other'

EMPLOYEE_DOCUMENT_CATEGORY_CHOICES = [
    (EMP_DOC_IDENTITY,   'Identity'),
    (EMP_DOC_EDUCATION,  'Education'),
    (EMP_DOC_EMPLOYMENT, 'Employment'),
    (EMP_DOC_TAX_PROOF,  'Tax proof'),
    (EMP_DOC_BENEFITS,   'Benefits'),
    (EMP_DOC_OTHER,      'Other'),
]

EMP_DOC_PENDING  = 'pending'
EMP_DOC_VERIFIED = 'verified'
EMP_DOC_REJECTED = 'rejected'

EMPLOYEE_DOCUMENT_STATUS_CHOICES = [
    (EMP_DOC_PENDING,  'Pending'),
    (EMP_DOC_VERIFIED, 'Verified'),
    (EMP_DOC_REJECTED, 'Rejected'),
]


class EmployeeDocumentSubmission(models.Model):
    """A single employee's 'submit a document for verification' record —
    category + filename + optional expiry date in, a pending/verified/
    rejected review state out. `file` is null only for rows submitted before
    files were stored; `reviewed_at`/`reviewed_by` are provided for a future
    HR review step, kept null until that review UI exists."""
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee     = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='document_submissions')
    category     = models.CharField(max_length=20, choices=EMPLOYEE_DOCUMENT_CATEGORY_CHOICES)
    file_name    = models.CharField(max_length=255)
    file         = models.FileField(upload_to=employee_document_submission_upload_path, storage=AuthenticatedImageKitStorage(), null=True, blank=True)
    # Set when the document is proof for one item of the employee's tax declaration
    # (a key of payroll.tax_declaration_schema, or 'HRA'); blank for ordinary documents.
    tax_item         = models.CharField(max_length=40, blank=True, default='', db_index=True)
    # Policy / account / receipt number quoted on the proof, so HR can cross-check it.
    reference_number = models.CharField(max_length=60, blank=True, default='')
    expiry_date  = models.DateField(null=True, blank=True)
    status       = models.CharField(max_length=10, choices=EMPLOYEE_DOCUMENT_STATUS_CHOICES, default=EMP_DOC_PENDING, db_index=True)
    reviewed_at  = models.DateTimeField(null=True, blank=True)
    reviewed_by  = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_document_submissions',
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employee_document_submissions'
        ordering = ['-submitted_at']

    def __str__(self) -> str:
        return f'{self.file_name} ({self.get_category_display()}) — {self.employee_id}'


# ─── Phase 6A — leave ledger and holiday calendars (additive) ──────────────
from apps.hrms.models_leave_ledger import LeaveType, LeaveTransaction  # noqa: E402,F401
from apps.hrms.models_holiday_calendar import (  # noqa: E402,F401
    HolidayCalendar, HolidayCalendarEntry, HolidayCalendarAssignment,
)

# ─── Phase 8A Task B — onboarding/offboarding checklists (additive) ────────
from apps.hrms.models_checklist import (  # noqa: E402,F401
    ChecklistTemplate, ChecklistTaskTemplate, ChecklistInstance, ChecklistTaskInstance,
)

# ─── Phase 8B Task A/B/C/H — expenses, separation links, help desk threads, v2 flags (additive) ───
from apps.hrms.models_expense_v2 import ExpenseCategory, ExpenseClaim, ExpenseLine  # noqa: E402,F401
from apps.hrms.models_separation_v2 import SeparationFinalSettlementLink, AlumniRecord  # noqa: E402,F401
from apps.hrms.models_helpdesk_v2 import HelpDeskCategory, TicketThread, TicketMessage  # noqa: E402,F401
from apps.hrms.models_v2_flags import ModuleV2Entitlement  # noqa: E402,F401

# ─── Phase 8B gap-closure — travel requests, exit interviews, KB/satisfaction/merge/round-robin (additive) ───
from apps.hrms.models_expense_v2b import TravelRequest, TravelExpenseClaimLink  # noqa: E402,F401
from apps.hrms.models_separation_v2b import ExitInterview, SeparationChecklistLink  # noqa: E402,F401
from apps.hrms.models_helpdesk_v2b import (  # noqa: E402,F401
    KnowledgeBaseArticle, TicketSatisfactionRating, TicketMergeRecord, RoundRobinAssignmentState,
)
from apps.hrms.models_project_assignment import ProjectAssignment, ProjectAssignmentEvent, ProjectSyncLog, ProjectTask  # noqa: E402,F401
