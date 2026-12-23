"""Effective-dated company code PF overrides and employee PF settings.

BranchPayrollConfigRevision: every saved company code PF override, append-only, dated. Payroll for a period uses the
revision in force on the period's last day; an earlier revision keeps applying to earlier periods, so a change never
rewrites history. A value left empty in a revision means "use the system default" (never zero or no).

EmployeePFSettings: the authorized employee-level PF facts the company code cannot know: PF membership (an "excluded
employee" joined above the wage ceiling and is not a member), EPS eligibility, an approved higher-wage contribution and
voluntary PF (VPF).

EpsWageCeilingRevision: the company's EPS (pension) wage ceiling, dated, separate from the PF wage ceiling. Each day of
payroll uses the revision in force on it (services_eps_ceiling, services_pf_calculation).
"""
import uuid

from django.conf import settings
from django.db import models


class BranchPayrollConfigRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch_config = models.ForeignKey(
        'payroll.BranchPayrollConfig', on_delete=models.CASCADE, related_name='revisions',
    )
    effective_from = models.DateField()
    # The PF override in force from effective_from: pf_applicability, pf_employee_rate, pf_employer_rate,
    # pf_contribution_basis, pf_wage_ceiling. A missing or null value inherits the system default. Revisions saved before
    # Dec 2026 may also hold employer_pf_in_ctc, which is kept as history and ignored (employer PF is on top of CTC).
    pf_settings = models.JSONField(default=dict)
    reason = models.CharField(max_length=500, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_branch_config_revisions'
        ordering = ['effective_from', 'created_at']
        constraints = [
            models.UniqueConstraint(fields=['branch_config', 'effective_from'], name='branch_config_revision_date_uniq'),
        ]

    def __str__(self):
        return f'{self.branch_config_id} PF override from {self.effective_from}'


class EmployeePFSettings(models.Model):
    MEMBER = 'member'
    EXCLUDED = 'excluded'
    MEMBERSHIP_CHOICES = [
        (MEMBER, 'PF member'),
        (EXCLUDED, 'Excluded employee (joined above the wage ceiling, not a member)'),
    ]

    EPS_ELIGIBLE = 'eligible'
    EPS_INELIGIBLE_WAGES = 'ineligible_wages'
    EPS_INELIGIBLE_OTHER = 'ineligible_other'
    EPS_CHOICES = [
        (EPS_ELIGIBLE, 'EPS member'),
        (EPS_INELIGIBLE_WAGES, 'Not in EPS: joined with wages above the pension ceiling'),
        (EPS_INELIGIBLE_OTHER, 'Not in EPS: other reason'),
    ]

    BASIS_INHERIT = ''
    BASIS_STATUTORY = 'statutory'
    BASIS_HIGHER_WAGES = 'higher_wages'
    BASIS_CHOICES = [
        (BASIS_INHERIT, 'Company code setting'),
        (BASIS_STATUTORY, 'Statutory capped wages'),
        (BASIS_HIGHER_WAGES, 'Approved higher wages'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='pf_settings')
    pf_membership = models.CharField(max_length=20, choices=MEMBERSHIP_CHOICES, default=MEMBER)
    eps_status = models.CharField(max_length=20, choices=EPS_CHOICES, default=EPS_ELIGIBLE)
    contribution_basis = models.CharField(max_length=20, choices=BASIS_CHOICES, blank=True, default=BASIS_INHERIT)
    higher_wage_ceiling = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text='Approved higher wages only: cap on the contribution base. Empty = actual PF wages.',
    )
    eps_on_higher_wages = models.BooleanField(
        default=False, help_text='Approved higher pension: EPS on the higher contribution base instead of the ceiling.',
    )
    vpf_rate = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        help_text='Voluntary PF as a % of the PF contribution base (employee only; the employer does not match it).',
    )
    reason = models.CharField(max_length=500, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_employee_pf_settings'

    def __str__(self):
        return f'PF settings – {self.employee_id}'


class EpsWageCeilingRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    effective_from = models.DateField(unique=True)
    wage_ceiling = models.DecimalField(max_digits=10, decimal_places=2, help_text='EPS pensionable wages cap, per month.')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_eps_wage_ceiling_revisions'
        ordering = ['effective_from']

    def __str__(self):
        return f'EPS wage ceiling {self.wage_ceiling} from {self.effective_from}'
