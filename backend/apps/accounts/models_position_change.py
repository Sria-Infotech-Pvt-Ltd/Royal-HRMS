"""
Position Change Request & Approval — the only way a position somebody already holds can change.

  PositionChangeRequest   one proposed change: the reporting manager raises it, HR decides, the approval applies it.
  PositionChangeDocument  optional supporting files of a request.
  PositionChangeHistory   append-only ledger, one row per final decision. A database trigger (migration 0251) refuses UPDATE and
                          DELETE on it, so earlier history can never be overwritten or removed.
  PositionChangeSettings  the company's rules for the workflow (one row).
  PositionChangeApprover  who decides for which branch, when HR Admin names people instead of leaving it to the branch's HR.

The position itself is not stored here: a change is applied as a dated Placement through services_placement.assign_position(),
which refuses to move anyone unless it is given the approved request. Titles and departments are also kept as text, so a later
rename of a position or unit does not rewrite what was approved.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.constraints import CheckConstraint, UniqueConstraint

from core.storage import AuthenticatedImageKitStorage


def position_change_document_path(instance: 'PositionChangeDocument', filename: str) -> str:
    return f'position_change_documents/{instance.request_id}/{filename}'


class PositionChangeRequest(models.Model):
    TYPE_PROMOTION = 'promotion'
    TYPE_INTERNAL_TRANSFER = 'internal_transfer'
    TYPE_ROLE_CHANGE = 'role_change'
    TYPE_DEMOTION = 'demotion'
    TYPE_DEPARTMENT_CHANGE = 'department_change'
    TYPE_OTHER = 'other'
    TYPE_CHOICES = [
        (TYPE_PROMOTION, 'Promotion'),
        (TYPE_INTERNAL_TRANSFER, 'Internal Transfer'),
        (TYPE_ROLE_CHANGE, 'Role Change'),
        (TYPE_DEMOTION, 'Demotion'),
        (TYPE_DEPARTMENT_CHANGE, 'Department Change'),
        (TYPE_OTHER, 'Other'),
    ]

    STATUS_DRAFT = 'draft'
    STATUS_PENDING = 'pending_hr'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Draft'),
        (STATUS_PENDING, 'Pending HR Approval'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Given when the request is submitted (platform_core number series); a draft has none yet.
    request_number = models.CharField(max_length=30, unique=True, null=True, blank=True)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='position_change_requests')

    # The seat held when the request was submitted. An approval is refused if the employee holds another one by then.
    previous_position = models.ForeignKey('accounts.Position', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    previous_position_title = models.CharField(max_length=150, blank=True, default='')
    previous_department = models.CharField(max_length=150, blank=True, default='')

    # Blank only while the request is a draft.
    new_position = models.ForeignKey('accounts.Position', on_delete=models.PROTECT, null=True, blank=True, related_name='position_change_requests')
    new_position_title = models.CharField(max_length=150, blank=True, default='')
    new_department = models.CharField(max_length=150, blank=True, default='')
    new_reporting_manager = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='+')

    change_type = models.CharField(max_length=20, choices=TYPE_CHOICES, blank=True, default='')
    effective_date = models.DateField(null=True, blank=True)
    reason = models.TextField(blank=True, default='')
    comments = models.TextField(blank=True, default='')

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='raised_position_changes')
    submitted_at = models.DateTimeField(null=True, blank=True)
    # Raised by an administrator because the employee has no reporting manager: allowed only while the company has switched that
    # exception on, always with a reason, and audited on its own.
    is_admin_override = models.BooleanField(default=False)
    override_reason = models.TextField(blank=True, default='')

    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='decided_position_changes')
    decided_at = models.DateTimeField(null=True, blank=True)
    # The approver's note, the mandatory reason for a rejection, or why the request was cancelled.
    decision_note = models.TextField(blank=True, default='')
    # When the employee was actually moved. Blank on an approved request whose effective date has not come yet.
    applied_at = models.DateTimeField(null=True, blank=True)
    apply_error = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_position_change_requests'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-submitted_at'], name='pcr_status_submitted_idx'),
            models.Index(fields=['employee', 'status'], name='pcr_employee_status_idx'),
            models.Index(fields=['requested_by', '-created_at'], name='pcr_requester_created_idx'),
        ]
        constraints = [
            # One undecided request per employee, whoever raises it and however often Submit is pressed.
            UniqueConstraint(fields=['employee'], condition=Q(status='pending_hr'), name='pcr_one_pending_per_employee'),
            CheckConstraint(
                condition=Q(status__in=['draft', 'cancelled']) | (Q(request_number__isnull=False) & Q(new_position__isnull=False) & Q(effective_date__isnull=False)),
                name='pcr_submitted_is_complete',
            ),
            # An approval always names who gave it and when, so an unapproved move cannot be dressed up as an approved one.
            CheckConstraint(
                condition=~Q(status='approved') | (Q(decided_by__isnull=False) & Q(decided_at__isnull=False)),
                name='pcr_approved_has_approver',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.request_number or "Draft"} ({self.get_status_display()})'

    @property
    def is_scheduled(self) -> bool:
        """Approved, but the effective date has not come yet, so the employee still holds the old position."""
        return self.status == self.STATUS_APPROVED and self.applied_at is None


class PositionChangeDocument(models.Model):
    ALLOWED_MIME_TYPES = {'application/pdf', 'image/jpeg', 'image/png'}
    MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
    MAX_PER_REQUEST = 5

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(PositionChangeRequest, on_delete=models.CASCADE, related_name='documents')
    file = models.FileField(upload_to=position_change_document_path, storage=AuthenticatedImageKitStorage(), max_length=255)
    file_name = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_position_change_documents'
        ordering = ['created_at']

    def __str__(self) -> str:
        return self.file_name


class PositionChangeHistory(models.Model):
    """One row per final decision. Everything a reader needs is copied here, names included: nothing is looked up later."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(PositionChangeRequest, on_delete=models.PROTECT, related_name='history')
    request_number = models.CharField(max_length=30)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='position_change_history')
    previous_position = models.CharField(max_length=150, blank=True, default='')
    new_position = models.CharField(max_length=150)
    previous_department = models.CharField(max_length=150, blank=True, default='')
    new_department = models.CharField(max_length=150, blank=True, default='')
    change_type = models.CharField(max_length=20, choices=PositionChangeRequest.TYPE_CHOICES)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    requested_by_name = models.CharField(max_length=255)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    decided_by_name = models.CharField(max_length=255, blank=True, default='')
    requested_at = models.DateTimeField()
    decided_at = models.DateTimeField()
    effective_date = models.DateField()
    reason = models.TextField()
    decision_note = models.TextField(blank=True, default='')
    final_status = models.CharField(max_length=12, choices=PositionChangeRequest.STATUS_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_position_change_history'
        ordering = ['-decided_at', '-created_at']
        verbose_name_plural = 'position change history'
        indexes = [models.Index(fields=['employee', '-decided_at'], name='pch_employee_decided_idx')]

    def __str__(self) -> str:
        return f'{self.request_number}: {self.previous_position} -> {self.new_position} ({self.get_final_status_display()})'


class PositionChangeSettings(models.Model):
    """The company's rules for the workflow. One row, read through services_position_change_access.workflow_settings()."""
    MAX_BACKDATE_LIMIT = 365

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Always True and unique, so a second row cannot be created.
    is_singleton = models.BooleanField(default=True, unique=True, editable=False)
    # How many days before the submission date a change may take effect.
    max_backdate_days = models.PositiveSmallIntegerField(default=90)
    # Lets an administrator raise the request for someone who has no reporting manager (managers and HR). HR still approves it.
    can_admin_raise = models.BooleanField(default=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_position_change_settings'
        verbose_name_plural = 'position change settings'

    def __str__(self) -> str:
        return 'Position change settings'


class PositionChangeApprover(models.Model):
    """A person named to decide position changes for one branch, or for every branch when `branch` is blank."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='position_change_approver_rows')
    branch = models.ForeignKey('branch.Branch', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_position_change_approvers'
        ordering = ['created_at']
        constraints = [
            UniqueConstraint(fields=['user', 'branch'], condition=Q(branch__isnull=False), name='pca_user_branch_unique'),
            UniqueConstraint(fields=['user'], condition=Q(branch__isnull=True), name='pca_user_all_branches_unique'),
        ]

    def __str__(self) -> str:
        return f'{self.user_id} for {self.branch_id or "all branches"}'
