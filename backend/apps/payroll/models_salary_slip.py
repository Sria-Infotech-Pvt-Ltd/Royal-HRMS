"""
Salary slips made by the new engine, and Additional Salary.

Every slip here is a SHADOW slip until the switch-over is approved (`is_shadow`): nothing in today's payroll (cycles, payslips,
bank files, ECR, Form 16, self-service) reads these tables, so they cannot change what anyone is paid. One slip per employee per
period: overlapping non-cancelled slips are refused by services_salary_slip (under a row lock on the employee).
"""
import uuid

from django.db import models


class SalarySlip(models.Model):
    STATUS_DRAFT, STATUS_SUBMITTED, STATUS_CANCELLED, STATUS_WITHHELD = 'draft', 'submitted', 'cancelled', 'withheld'
    STATUS_CHOICES = [(STATUS_DRAFT, 'Draft'), (STATUS_SUBMITTED, 'Submitted'), (STATUS_CANCELLED, 'Cancelled'), (STATUS_WITHHELD, 'Withheld')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='salary_slips')
    period_start = models.DateField()
    period_end = models.DateField()
    posting_date = models.DateField()
    structure = models.ForeignKey('payroll.PayStructure', on_delete=models.PROTECT, related_name='salary_slips')
    assignment = models.ForeignKey('payroll.EmployeeCompensation', on_delete=models.PROTECT, related_name='salary_slips',
                                   help_text='The assignment in force at the end of the period.')
    segments = models.JSONField(default=list, help_text='Each assignment share of the period: dates, structure, payment days.')
    currency = models.CharField(max_length=3, default='INR')
    total_working_days = models.DecimalField(max_digits=5, decimal_places=2)
    payment_days = models.DecimalField(max_digits=5, decimal_places=2)
    leave_without_pay = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    absent_days = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gross_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_deduction = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    rounded_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    net_pay_in_words = models.CharField(max_length=300, blank=True)
    tax_sheet = models.JSONField(null=True, blank=True, help_text='Income tax computation behind this slip tax line (shadow). Amounts only for payroll.view and the employee.')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    is_shadow = models.BooleanField(default=True, help_text='Made alongside live payroll for comparison; never paid.')
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    submitted_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    submitted_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_salary_slips'
        ordering = ['-period_start', 'employee__employee_id']
        indexes = [models.Index(fields=['employee', 'period_start', 'period_end'], name='slip_emp_period_idx')]
        constraints = [
            models.CheckConstraint(condition=models.Q(period_end__gte=models.F('period_start')), name='slip_end_not_before_start'),
            # The same exact period twice is refused by the database; partly overlapping periods by the service.
            models.UniqueConstraint(fields=['employee', 'period_start', 'period_end'], condition=~models.Q(status='cancelled'),
                                    name='slip_one_live_per_employee_period'),
        ]

    def __str__(self):
        return f'Salary slip {self.employee_id} {self.period_start} to {self.period_end}'


class SalarySlipLine(models.Model):
    GROUP_CHOICES = [('earning', 'Earning'), ('deduction', 'Deduction')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slip = models.ForeignKey(SalarySlip, on_delete=models.CASCADE, related_name='lines')
    component_code = models.CharField(max_length=40)
    label = models.CharField(max_length=100)
    group = models.CharField(max_length=10, choices=GROUP_CHOICES)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    default_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text='Before proration.')
    additional_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    is_statistical = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_salary_slip_lines'
        ordering = ['order']
        constraints = [models.UniqueConstraint(fields=['slip', 'component_code'], name='slip_line_one_per_component')]

    def __str__(self):
        return f'{self.slip_id} {self.component_code}'


class AdditionalSalary(models.Model):
    """A one-off amount for one employee on one payroll date (bonus, arrear, recovery ...), pulled into the slip whose period
    contains that date. `overwrite_existing` replaces the component's calculated amount instead of adding to it."""

    STATUS_DRAFT, STATUS_SUBMITTED, STATUS_CANCELLED = 'draft', 'submitted', 'cancelled'
    STATUS_CHOICES = [(STATUS_DRAFT, 'Draft'), (STATUS_SUBMITTED, 'Submitted'), (STATUS_CANCELLED, 'Cancelled')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='additional_salaries')
    component = models.ForeignKey('payroll.PayComponent', on_delete=models.PROTECT, related_name='additional_salaries')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payroll_date = models.DateField()
    overwrite_existing = models.BooleanField(default=False)
    deduct_full_tax_on_selected_payroll_date = models.BooleanField(default=False)
    reason = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_additional_salaries'
        ordering = ['-payroll_date']
        indexes = [models.Index(fields=['employee', 'status', 'payroll_date'], name='addl_emp_status_date_idx')]

    def __str__(self):
        return f'Additional salary {self.employee_id} {self.payroll_date}'
