import uuid

from django.conf import settings
from django.db import models


class EmployeePayrollStatus(models.Model):
    """Whether payroll calculates pay for an employee. An employee without a row is active; HR marks someone inactive in
    Salary Setup to leave them out of every payroll run until they are made active again. (Different from PayrollHold,
    which calculates the pay and only keeps it out of the payment file.)"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='payroll_status',
    )
    is_payroll_active = models.BooleanField(default=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_employee_status'

    def __str__(self):
        return f'{self.employee_id} payroll {"active" if self.is_payroll_active else "inactive"}'
