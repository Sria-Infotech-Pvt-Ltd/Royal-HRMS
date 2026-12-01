"""Income and tax already paid with a previous employer in the same financial year (a mid-year joiner), used in the tax projection.
These are financial figures: show them only to payroll.view, and never log them."""
import uuid

from django.db import models


class PreviousEmployerIncome(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='previous_employer_incomes')
    financial_year_start = models.PositiveIntegerField(help_text='Calendar year the financial year starts in, e.g. 2026 for FY 2026-27.')
    income = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text='Taxable salary received from the previous employer this year.')
    tax_deducted = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text='Tax the previous employer already deducted.')
    note = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_previous_employer_incomes'
        ordering = ['-financial_year_start']
        constraints = [models.UniqueConstraint(fields=['employee', 'financial_year_start'], name='previous_employer_one_per_year')]

    def __str__(self):
        return f'Previous employer income {self.employee_id} FY{self.financial_year_start}'
