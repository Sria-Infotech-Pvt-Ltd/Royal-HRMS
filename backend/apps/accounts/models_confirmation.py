"""
Confirming an employee after probation ("Perform an action" > Confirmation > Probation completed).

EmployeeConfirmation is one confirmation: what HR entered, what the record looked like before, when it takes effect, and how far the
letters and the e-mail got. It is never edited into something else: a wrong scheduled one is cancelled and a new one is made.
EmployeeIdChange links every ID a person held to the one that replaced it, so an old ID is never given to anybody else.

annual_ctc and salary_breakup are pay data: they are returned only to people holding payroll.view and never written to a log.
"""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class EmployeeConfirmation(models.Model):
    STATUS_SCHEDULED = 'scheduled'   # saved, waits for its effective date
    STATUS_APPLIED = 'applied'
    STATUS_CANCELLED = 'cancelled'

    EMAIL_WAITING = 'waiting'
    EMAIL_SENDING = 'sending'
    EMAIL_SENT = 'sent'
    EMAIL_FAILED = 'failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Made by the screen when the dialog opens: the same key again is the same click again, never a second confirmation.
    request_key = models.UUIDField(unique=True)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='confirmations')
    status = models.CharField(max_length=12, default=STATUS_SCHEDULED, db_index=True)
    effective_date = models.DateField()
    annual_ctc = models.DecimalField(max_digits=12, decimal_places=2)
    salary_structure = models.ForeignKey('payroll.SalaryStructure', on_delete=models.SET_NULL, null=True, related_name='+')
    salary_record = models.ForeignKey('payroll.EmployeeSalaryConfig', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    salary_breakup = models.JSONField(default=dict, blank=True)   # the figures printed on the letter, exactly as calculated on apply
    designation = models.CharField(max_length=150, blank=True)
    before = models.JSONField(default=dict, blank=True)           # employee_id, employee_type, employment_status and designation until then
    new_employee_id = models.CharField(max_length=20, blank=True)
    # The completed internship printed on the certificate; blank when the person has none, and then no certificate is made.
    internship_start = models.DateField(null=True, blank=True)
    internship_end = models.DateField(null=True, blank=True)
    internship_role = models.CharField(max_length=150, blank=True)
    remarks = models.CharField(max_length=300, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    apply_error = models.CharField(max_length=300, blank=True)
    email_state = models.CharField(max_length=10, default=EMAIL_WAITING, db_index=True)
    email_attempts = models.PositiveSmallIntegerField(default=0)
    email_started_at = models.DateTimeField(null=True, blank=True)
    email_error = models.CharField(max_length=300, blank=True)
    emailed_to = models.EmailField(blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employee_confirmations'
        ordering = ['-created_at']
        constraints = [
            # With the unique request_key, the database's own guarantee behind "clicking Apply twice".
            models.UniqueConstraint(fields=['employee'], condition=Q(status='scheduled'), name='uniq_scheduled_employee_confirmation'),
        ]

    def __str__(self) -> str:
        return f'Confirmation of {self.employee_id} on {self.effective_date} ({self.status})'

    @property
    def has_internship(self) -> bool:
        return bool(self.internship_start and self.internship_end)

    @property
    def internship_dates(self) -> tuple | None:
        return (self.internship_start, self.internship_end) if self.has_internship else None


class EmployeeIdChange(models.Model):
    """One ID replaced by another when the person was confirmed. Rows are only ever added."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='employee_id_changes')
    old_employee_id = models.CharField(max_length=20, blank=True, db_index=True)
    new_employee_id = models.CharField(max_length=20, unique=True)
    effective_date = models.DateField()
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employee_id_changes'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.old_employee_id or "-"} -> {self.new_employee_id}'
