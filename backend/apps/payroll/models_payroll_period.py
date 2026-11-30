"""
Payroll Period: the span (usually a financial year) that income tax is projected over, split into pay sub-periods by the
pay frequency. Sub-periods are derived, never stored, by `period_dates.sub_periods`.
"""
import uuid

from django.db import models

from apps.payroll.models_pay_structure import PayStructure


class PayrollPeriod(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    legal_entity = models.ForeignKey(
        'platform_core.LegalEntity', on_delete=models.PROTECT, null=True, blank=True, related_name='payroll_periods',
        help_text='Blank = the company (today there is one).',
    )
    start_date = models.DateField()
    end_date = models.DateField()
    frequency = models.CharField(max_length=20, choices=PayStructure.FREQUENCY_CHOICES, default=PayStructure.FREQ_MONTHLY)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_payroll_periods'
        ordering = ['-start_date']
        constraints = [
            models.CheckConstraint(condition=models.Q(end_date__gt=models.F('start_date')), name='payroll_period_end_after_start'),
            models.UniqueConstraint(fields=['legal_entity', 'start_date', 'end_date'], name='payroll_period_unique_span'),
        ]

    def __str__(self):
        return f'{self.name} ({self.start_date} to {self.end_date})'
