"""
Payroll Entry: one bulk run of the new engine for a period (shadow mode: the slips it makes are shadow slips, nothing here
reaches live payroll or payments).

  PayrollEntry          one run: the period, the filters that picked the employees, the status, progress counters, who prepared
                        it and who submitted it (never the same person), and who cancelled it and why.
  PayrollEntryEmployee  one row per employee picked, with the slip made for them and, when it failed, the reason (code and
                        reason only, never an amount). These rows are what make the run resumable: a crash leaves them
                        pending, and the next run picks up exactly those.

At most ONE active (not cancelled) entry per period: the database refuses a second one for the same dates, and the service
refuses an overlapping one. Nothing is ever deleted: a cancelled entry and its slips stay, with who cancelled them and when.
"""
import uuid

from django.db import models


class PayrollEntry(models.Model):
    STATUS_DRAFT, STATUS_CREATING, STATUS_SLIPS_CREATED = 'draft', 'creating', 'slips_created'
    STATUS_SUBMITTED, STATUS_CANCELLED = 'submitted', 'cancelled'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Draft'), (STATUS_CREATING, 'Creating slips'), (STATUS_SLIPS_CREATED, 'Slips created'),
        (STATUS_SUBMITTED, 'Submitted'), (STATUS_CANCELLED, 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period_start = models.DateField()
    period_end = models.DateField()
    posting_date = models.DateField()
    filters = models.JSONField(default=dict, blank=True, help_text='What picked the employees: branch, department, designation.')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    is_shadow = models.BooleanField(default=True, help_text='The slips are shadow slips until the switch-over is approved.')

    total_employees = models.PositiveIntegerField(default=0)
    processed_count = models.PositiveIntegerField(default=0, help_text='Employees finished (created or failed).')
    created_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    heartbeat_at = models.DateTimeField(null=True, blank=True, help_text='Last sign of life from the run; an old one means it stopped.')
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    prepared_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    run_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                               help_text='Whoever last started slip creation. Counts as preparing: they cannot submit.')
    submitted_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    submitted_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_entries'
        ordering = ['-period_start', '-created_at']
        constraints = [
            models.CheckConstraint(condition=models.Q(period_end__gte=models.F('period_start')), name='entry_end_not_before_start'),
            models.UniqueConstraint(fields=['period_start', 'period_end'], condition=~models.Q(status='cancelled'),
                                    name='payroll_entry_one_active_per_period'),
        ]

    def __str__(self):
        return f'Payroll entry {self.period_start} to {self.period_end} ({self.status})'


class PayrollEntryEmployee(models.Model):
    STATUS_PENDING, STATUS_CREATED, STATUS_FAILED = 'pending', 'created', 'failed'
    STATUS_SUBMITTED, STATUS_CANCELLED = 'submitted', 'cancelled'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'), (STATUS_CREATED, 'Slip created'), (STATUS_FAILED, 'Failed'),
        (STATUS_SUBMITTED, 'Submitted'), (STATUS_CANCELLED, 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entry = models.ForeignKey(PayrollEntry, on_delete=models.CASCADE, related_name='employees')
    employee = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='payroll_entry_rows')
    slip = models.ForeignKey('payroll.SalarySlip', on_delete=models.SET_NULL, null=True, blank=True, related_name='entry_rows')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    error = models.CharField(max_length=500, blank=True, help_text='Why the slip could not be made: employee code and reason, no amounts.')
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_entry_employees'
        ordering = ['employee__employee_id']
        indexes = [models.Index(fields=['entry', 'status'], name='entryemp_entry_status_idx')]
        constraints = [models.UniqueConstraint(fields=['entry', 'employee'], name='entry_one_row_per_employee')]

    def __str__(self):
        return f'{self.entry_id} {self.employee_id} {self.status}'
