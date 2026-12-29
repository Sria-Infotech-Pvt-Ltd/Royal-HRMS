import uuid

from django.db import models


NOTIFICATION_TYPE_CHOICES = [
    ('leave_applied',          'Leave Applied'),
    ('leave_manager_approved', 'Leave Approved by Manager'),
    ('leave_manager_rejected', 'Leave Rejected by Manager'),
    ('leave_hr_approved',      'Leave Approved by HR'),
    ('leave_hr_rejected',      'Leave Rejected by HR'),
    ('leave_cancelled',        'Leave Cancelled'),
    ('attendance',             'Attendance'),
    ('regularization',         'Regularization'),
    ('permission',             'Permission'),
    ('holiday',                'Holiday'),
    ('announcement',           'Announcement'),
    ('birthday',               'Birthday'),
    ('promotion',              'Promotion'),
    ('security_alert',         'Security Alert'),
    ('expense_submitted',      'Expense Submitted'),
    ('expense_status',         'Expense Status Update'),
    ('separation_submitted',   'Separation Request Submitted'),
    ('separation_status',      'Separation Status Update'),
    ('document_uploaded',      'Document Uploaded'),
    ('password_reset',         'Password Reset'),
    ('employee_confirmed',     'Employee Confirmed'),
    ('salary_updated',         'Salary Updated'),
    ('project_sync_alert',     'Project Sync Alert'),
    ('face_registration_status', 'Face ID Registration Status'),
    ('timesheet_submitted',      'Timesheet Submitted'),
    ('timesheet_returned',       'Timesheet Sent Back'),
    ('timesheet_approved',       'Timesheet Approved'),
    ('timesheet_reminder',       'Timesheet Reminder'),
    ('hr_help_request',          'HR Help Request'),
    ('payslip_ready',            'Payslip Ready'),
    ('payslip_query_raised',     'Payslip Query Raised'),
    ('payslip_query_answered',   'Payslip Query Answered'),
    ('appraisal',                'Appraisal'),
    ('position_change_request',  'Position Change Request'),
    ('position_changed',         'Position Changed'),
]

MODULE_CHOICES = [
    ('leave',          'Leave'),
    ('attendance',     'Attendance'),
    ('regularization', 'Regularization'),
    ('permission',     'Permission'),
    ('holiday',        'Holiday'),
    ('announcement',   'Announcement'),
    ('birthday',       'Birthday'),
    ('promotion',      'Promotion'),
    ('security',       'Security'),
    ('expense',        'Expense'),
    ('separation',     'Separation'),
    ('documents',      'Documents'),
    ('confirmation',   'Confirmation'),
    ('payroll',        'Payroll'),
    ('system',         'System'),
    ('facial_recognition', 'Facial Recognition'),
    ('timesheet',      'Timesheet'),
    ('performance',    'Performance'),
    ('position_change', 'Position Change'),
]


class Notification(models.Model):
    id                = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user              = models.ForeignKey(
        'accounts.User', on_delete=models.CASCADE, related_name='notifications',
    )
    title             = models.CharField(max_length=255)
    message           = models.TextField()
    notification_type = models.CharField(max_length=50, choices=NOTIFICATION_TYPE_CHOICES, db_index=True)
    module            = models.CharField(max_length=50, choices=MODULE_CHOICES, db_index=True)
    reference_id      = models.CharField(max_length=100, blank=True, default='')
    is_read           = models.BooleanField(default=False, db_index=True)
    # True when this notice asks the person to ACT as an approver (a request waiting for them), False when it is about their own request or
    # an announcement. The bell uses it to open the approvals screen instead of the person's own page.
    is_for_approver   = models.BooleanField(default=False)
    created_by        = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='created_notifications',
    )
    created_at        = models.DateTimeField(auto_now_add=True)
    updated_at        = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'notifications'
        ordering = ['-created_at']
        indexes = [
            # Phase 4: (user, is_read) is the single highest-traffic query in
            # this table — the unread-count bell-poll (called every 60s per
            # active user), the notification list, and mark-all-read all
            # filter on exactly this pair. Today `user` (FK auto-index) and
            # `is_read` (standalone) are separate indexes, requiring an
            # intersection instead of one covering index.
            models.Index(fields=['user', 'is_read'], name='notif_user_read_idx'),
            # Phase 4: the paginated notification list is always scoped to
            # one user and ordered by created_at — no index currently backs
            # that combination.
            models.Index(fields=['user', 'created_at'], name='notif_user_created_idx'),
        ]

    def __str__(self) -> str:
        return f'{self.title} → {self.user_id}'


class NotificationSettings(models.Model):
    """Per-user opt-in/out toggles for each notification category. A missing
    row (no settings saved yet) means every category defaults to enabled —
    see `apps.notifications.signals._category_enabled`."""
    id                     = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user                   = models.OneToOneField(
        'accounts.User', on_delete=models.CASCADE, related_name='notification_settings',
    )
    is_leave_enabled       = models.BooleanField(default=True)
    is_expense_enabled     = models.BooleanField(default=True)
    is_separation_enabled  = models.BooleanField(default=True)
    is_payroll_enabled     = models.BooleanField(default=True)
    is_approval_enabled    = models.BooleanField(default=True)
    is_document_enabled    = models.BooleanField(default=True)
    is_attendance_enabled  = models.BooleanField(default=True)
    is_system_enabled      = models.BooleanField(default=True)
    created_at             = models.DateTimeField(auto_now_add=True)
    updated_at             = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'notification_settings'

    def __str__(self) -> str:
        return f'NotificationSettings → {self.user_id}'
