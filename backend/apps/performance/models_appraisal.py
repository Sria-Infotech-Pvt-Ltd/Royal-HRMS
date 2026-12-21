"""Appraisal workflow additions to the existing ReviewCycle, Goal and PerformanceReview models.

Kept as abstract field groups (mixed into the models in models.py) so models.py stays small; every field here is a real
column on the existing tables. Nothing existing is renamed or removed: the original self / manager / HR fields keep their
meaning, and each rating (employee, manager, HR) stays in its own field so no stage overwrites another's evaluation.
"""
from django.conf import settings
from django.db import models

CYCLE_TYPE_CHOICES = [
    ('annual',      'Annual'),
    ('half_yearly', 'Half-yearly'),
    ('quarterly',   'Quarterly'),
    ('probation',   'Probation'),
    ('special',     'Special'),
]

DECISION_APPROVED = 'approved'
DECISION_REJECTED = 'rejected'
DECISION_CHOICES = [(DECISION_APPROVED, 'Approved'), (DECISION_REJECTED, 'Rejected')]


def _user_fk(related_name: str):
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=related_name,
    )


def _money():
    return models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)


def _percent():
    return models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)


def _score():
    return models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)


class CycleConfigFields(models.Model):
    """Type, extra deadlines, who is eligible, the template and the company-policy switches of a review cycle."""
    cycle_type         = models.CharField(max_length=20, choices=CYCLE_TYPE_CHOICES, default='annual')
    hr_calibration_due = models.DateField(null=True, blank=True)
    publication_date   = models.DateField(null=True, blank=True)
    # Eligibility. An empty list means "no restriction" on that dimension; selected_employees, when any are chosen,
    # limits the cycle to those people (who must still pass the other rules).
    branches           = models.ManyToManyField('branch.Branch', blank=True, related_name='review_cycles')
    departments        = models.JSONField(default=list, blank=True)
    employee_types     = models.JSONField(default=list, blank=True)
    selected_employees = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='review_cycles_selected')
    min_service_days   = models.PositiveSmallIntegerField(default=0)
    template           = models.ForeignKey(
        'performance.ReviewTemplate', on_delete=models.PROTECT, null=True, blank=True, related_name='cycles',
    )
    # Company policy.
    requires_final_approval  = models.BooleanField(default=True)
    allow_qualitative_review = models.BooleanField(default=False)  # appraise without goals where policy permits
    allow_disagreement       = models.BooleanField(default=True)
    launched_at              = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class GoalKpiFields(models.Model):
    """KRA / KPI detail of a goal, the employee's progress against it and the manager's goal-wise rating."""
    kra_name           = models.CharField(max_length=200, blank=True, default='')
    measurement_method = models.CharField(max_length=200, blank=True, default='')
    start_date         = models.DateField(null=True, blank=True)
    actual_achievement = models.CharField(max_length=500, blank=True, default='')
    completion_percent = models.PositiveSmallIntegerField(null=True, blank=True)
    manager_rating     = models.CharField(max_length=1, blank=True, default='')
    manager_comments   = models.TextField(blank=True, default='')

    class Meta:
        abstract = True


class ReviewWorkflowFields(models.Model):
    """Self-review extras, the manager's recommendations, HR calibration, management approval (performance and
    compensation decided separately), the employee's response, and cancellation."""
    template            = models.ForeignKey(
        'performance.ReviewTemplate', on_delete=models.SET_NULL, null=True, blank=True, related_name='reviews',
    )
    self_draft_saved_at = models.DateTimeField(null=True, blank=True)
    key_achievements    = models.TextField(blank=True, default='')
    employee_comments   = models.TextField(blank=True, default='')
    self_score          = _score()

    # Manager assessment, beyond manager_rating / manager_notes / development plan.
    manager_strengths               = models.TextField(blank=True, default='')
    manager_improvement_areas       = models.TextField(blank=True, default='')
    manager_training_recommendation = models.TextField(blank=True, default='')
    manager_remarks                 = models.TextField(blank=True, default='')  # internal: HR and approvers only
    recommend_increment             = models.BooleanField(default=False)
    proposed_increment_percent      = _percent()
    proposed_increment_amount       = _money()
    recommend_promotion             = models.BooleanField(default=False)
    proposed_designation            = models.CharField(max_length=100, blank=True, default='')
    recommend_pip                   = models.BooleanField(default=False)
    manager_score                   = _score()
    manager_returned_at             = models.DateTimeField(null=True, blank=True)
    manager_return_reason           = models.TextField(blank=True, default='')

    # HR calibration (final_rating / calibration_note / hr_calibrated_at live on the model).
    final_score                = _score()
    calibrated_by              = _user_fk('performance_reviews_calibrated')
    hr_increment_percent       = _percent()
    hr_increment_amount        = _money()
    hr_recommend_promotion     = models.BooleanField(default=False)
    hr_proposed_designation    = models.CharField(max_length=100, blank=True, default='')
    hr_training_recommendation = models.TextField(blank=True, default='')
    hr_internal_remarks        = models.TextField(blank=True, default='')

    # Management approval of the appraisal itself.
    approved_at      = models.DateTimeField(null=True, blank=True)
    approved_by      = _user_fk('performance_reviews_approved')
    approval_remarks = models.TextField(blank=True, default='')
    # Compensation and promotion are decided separately from the appraisal.
    increment_decision         = models.CharField(max_length=10, choices=DECISION_CHOICES, blank=True, default='')
    approved_increment_percent = _percent()
    approved_increment_amount  = _money()
    increment_effective_date   = models.DateField(null=True, blank=True)
    increment_decided_by       = _user_fk('performance_increments_decided')
    increment_decided_at       = models.DateTimeField(null=True, blank=True)
    promotion_decision         = models.CharField(max_length=10, choices=DECISION_CHOICES, blank=True, default='')
    approved_designation       = models.CharField(max_length=100, blank=True, default='')
    promotion_decided_by       = _user_fk('performance_promotions_decided')
    promotion_decided_at       = models.DateTimeField(null=True, blank=True)

    published_by           = _user_fk('performance_reviews_published')
    disagreement_raised_at = models.DateTimeField(null=True, blank=True)
    disagreement_remarks   = models.TextField(blank=True, default='')
    cancelled_at           = models.DateTimeField(null=True, blank=True)
    cancel_reason          = models.TextField(blank=True, default='')

    class Meta:
        abstract = True
