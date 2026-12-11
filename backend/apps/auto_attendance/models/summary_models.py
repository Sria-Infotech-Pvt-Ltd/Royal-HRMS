"""Calculated daily summary, durable aggregation work and append-only corrections."""
import uuid

from django.conf import settings
from django.db import models


class AutoDailySummary(models.Model):
    """Calculated result for one employee-day. Rebuilt from evidence; never the source of truth."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    working_date = models.DateField()
    branch = models.ForeignKey('branch.Branch', on_delete=models.PROTECT, related_name='+')
    status = models.CharField(max_length=24)
    review_required = models.BooleanField(default=False)
    first_observed_at = models.DateTimeField(null=True, blank=True)
    first_verified_in_at = models.DateTimeField(null=True, blank=True)
    latest_out_at = models.DateTimeField(null=True, blank=True)
    confirmed_seconds = models.PositiveIntegerField(default=0)
    observed_seconds = models.PositiveIntegerField(default=0)
    unverified_seconds = models.PositiveIntegerField(default=0)
    outside_seconds = models.PositiveIntegerField(default=0)
    result = models.JSONField(default=dict)
    result_hash = models.CharField(max_length=64, blank=True, default='')
    calculation_version = models.PositiveSmallIntegerField(default=0)
    calculated_at = models.DateTimeField(null=True, blank=True)
    # Server escalation bookkeeping (prevents duplicate escalations).
    escalated_at = models.DateTimeField(null=True, blank=True)
    reminders_sent = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_daily_summary'
        constraints = [models.UniqueConstraint(fields=['employee', 'working_date'], name='auto_summary_unique_day')]
        indexes = [models.Index(fields=['working_date', 'status'], name='auto_summary_day_status_idx')]

    def __str__(self) -> str:
        return f'Summary {self.employee_id} {self.working_date} ({self.status})'


class AutoAggregationWork(models.Model):
    """Durable work item per employee-day. `dirty_seq` is bumped by every change that needs recalculation;
    a worker may only clear the work if `processed_seq` reached the `dirty_seq` it read (epoch fence), so a
    newly arrived event is never lost to an older task. A lease bounds worker ownership."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    working_date = models.DateField()
    dirty_seq = models.PositiveBigIntegerField(default=1)
    processed_seq = models.PositiveBigIntegerField(default=0)
    lease_owner = models.CharField(max_length=64, blank=True, default='')
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    last_error = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_aggregation_work'
        constraints = [models.UniqueConstraint(fields=['employee', 'working_date'], name='auto_work_unique_day')]
        indexes = [models.Index(fields=['next_attempt_at'], name='auto_work_next_idx')]

    def __str__(self) -> str:
        return f'Work {self.employee_id} {self.working_date} seq {self.dirty_seq}/{self.processed_seq}'


class AutoCorrection(models.Model):
    """Append-only correction overlay. Raw events are never edited; a reversal is a new row pointing at the old."""

    KIND_ADD_EVENT = 'ADD_EVENT'
    KIND_CORRECT_TIME = 'CORRECT_TIME'
    KIND_EXCLUDE_EVENT = 'EXCLUDE_EVENT'
    KIND_ACKNOWLEDGE = 'ACKNOWLEDGE'
    KIND_REVERSE = 'REVERSE'
    KIND_CHOICES = [(k, k) for k in (KIND_ADD_EVENT, KIND_CORRECT_TIME, KIND_EXCLUDE_EVENT, KIND_ACKNOWLEDGE, KIND_REVERSE)]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    working_date = models.DateField()
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    payload = models.JSONField(default=dict)
    reason = models.CharField(max_length=300)
    basis_revision = models.CharField(max_length=32)
    reverses = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversed_by')
    request = models.ForeignKey('auto_attendance.AutoCorrectionRequest', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'auto_attendance_correction'
        indexes = [models.Index(fields=['employee', 'working_date'], name='auto_corr_emp_day_idx')]

    def __str__(self) -> str:
        return f'{self.kind} {self.employee_id} {self.working_date}'


class AutoCorrectionRequest(models.Model):
    """An employee's evidence-backed recovery request, decided through the SAME L1/L2 approver chain as attendance
    corrections (resolved by apps.accounts.services_approval). Approval only appends an AutoCorrection overlay: it never
    runs the AttendanceCorrection write path, so no AttendancePunch / AttendanceRecord is ever created or changed."""

    STATUS_PENDING = 'pending'
    STATUS_L2_PENDING = 'l2_pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [(s, s) for s in (STATUS_PENDING, STATUS_L2_PENDING, STATUS_APPROVED, STATUS_REJECTED, STATUS_CANCELLED)]
    STAGE_CHOICES = [('approved', 'Approved'), ('rejected', 'Rejected')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    working_date = models.DateField()
    kind = models.CharField(max_length=16)
    payload = models.JSONField(default=dict)
    reason = models.CharField(max_length=300)
    basis_revision = models.CharField(max_length=32)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    l1_approver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    l1_status = models.CharField(max_length=10, choices=STAGE_CHOICES, null=True, blank=True)
    l1_remarks = models.CharField(max_length=300, blank=True, default='')
    l1_actioned_at = models.DateTimeField(null=True, blank=True)
    l2_approver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    l2_status = models.CharField(max_length=10, choices=STAGE_CHOICES, null=True, blank=True)
    l2_remarks = models.CharField(max_length=300, blank=True, default='')
    l2_actioned_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_correction_request'
        indexes = [models.Index(fields=['status', 'created_at'], name='auto_req_status_idx')]

    def __str__(self) -> str:
        return f'Request {self.kind} {self.employee_id} {self.working_date} ({self.status})'
