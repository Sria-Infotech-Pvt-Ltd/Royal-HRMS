"""A payroll committee member's decision on a calculated payroll cycle. The rules live in apps/payroll/services_committee.py."""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class PayrollCommitteeDecision(models.Model):
    """One committee member's approval or send-back of one calculation of a payroll cycle.

    Kept as evidence: a recalculation never deletes a decision, it sets is_current=False, because the figures that decision judged
    no longer exist. payslip_count and net_pay_total record what the member saw when they decided. `level` is 1 (L1) today; it
    leaves room for a second committee level without a new table.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.ForeignKey(
        'payroll.PayrollCycle',
        on_delete=models.CASCADE,
        related_name='committee_decisions',
    )
    level = models.PositiveSmallIntegerField(default=1)
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payroll_committee_decisions',
    )
    is_approved = models.BooleanField(help_text='True = approved, False = sent back for correction.')
    note = models.TextField(blank=True)
    payslip_count = models.PositiveIntegerField()
    net_pay_total = models.DecimalField(max_digits=14, decimal_places=2)
    is_current = models.BooleanField(
        default=True,
        help_text='False once the payroll was recalculated after this decision.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_committee_decisions'
        ordering = ['created_at']
        constraints = [
            # One live decision per member per level; earlier calculations' decisions stay as history.
            models.UniqueConstraint(
                fields=['cycle', 'level', 'member'],
                condition=Q(is_current=True),
                name='committee_one_current_decision',
            ),
        ]

    def __str__(self):
        verdict = 'approved' if self.is_approved else 'sent back'
        return f'{self.member.full_name} {verdict} {self.cycle} (L{self.level})'
