"""
Opening balances for a mid-year go-live: what each employee had already earned, paid in tax and claimed before the new engine took over.

  OpeningBalanceBatch  one import (a CSV upload or a pull from live payroll) for a financial year and a cut-over month (the FIRST month the
                       new engine calculates). It carries its validation report and the maker-checker trail: the person who prepared it can
                       never approve it. Only an APPROVED batch is used by the tax projection, and at most one batch per year is approved.
  OpeningBalance       one row per employee: taxable earnings, tax already deducted, exemptions, and previous employer income and tax.

These are financial figures: only people with payroll.view see them, and they are never written to logs.
"""
import uuid

from django.db import models


class OpeningBalanceBatch(models.Model):
    SOURCE_CSV, SOURCE_LIVE = 'csv', 'live'
    STATUS_DRAFT, STATUS_APPROVED, STATUS_CANCELLED = 'draft', 'approved', 'cancelled'
    STATUS_CHOICES = [(STATUS_DRAFT, 'Draft'), (STATUS_APPROVED, 'Approved'), (STATUS_CANCELLED, 'Cancelled')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    financial_year_start = models.PositiveIntegerField(help_text='Calendar year the financial year starts in, e.g. 2026 for FY 2026-27.')
    cutover_month = models.DateField(help_text='First day of the first month the new engine calculates; earlier months come from these balances.')
    source = models.CharField(max_length=10, choices=[(SOURCE_CSV, 'CSV upload'), (SOURCE_LIVE, 'Live payroll')])
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    file_name = models.CharField(max_length=200, blank=True)
    validation = models.JSONField(default=dict, blank=True, help_text='errors / warnings with employee codes only, never amounts.')
    row_count = models.PositiveIntegerField(default=0)
    prepared_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    approved_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    approved_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_opening_balance_batches'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['financial_year_start'], condition=models.Q(status='approved'),
                                               name='opening_balance_one_approved_per_year')]

    def __str__(self):
        return f'Opening balances FY{self.financial_year_start} from {self.cutover_month} ({self.status})'


class OpeningBalance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    batch = models.ForeignKey(OpeningBalanceBatch, on_delete=models.CASCADE, related_name='rows')
    employee = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='opening_balances')
    taxable_earnings = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tds_deducted = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    exemptions = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    previous_employer_income = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    previous_employer_tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_opening_balances'
        ordering = ['employee__employee_id']
        constraints = [models.UniqueConstraint(fields=['batch', 'employee'], name='opening_balance_one_row_per_employee')]

    def __str__(self):
        return f'Opening balance {self.employee_id} batch {self.batch_id}'
