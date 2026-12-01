"""
Performance Management (module key 'performance') and Appraisal Cycles (module key
'appraisal') — two independently sellable modules in one app.

Performance Management   Goal, GoalUpdate, PerformanceFeedback
Appraisal Cycles         RatingScale, ReviewTemplate, AppraisalCycle, Appraisal,
                         AppraisalAnswer, AppraisalEvent

Company-wide achievement thresholds live in PerformanceSettings (one row per company);
a cycle may override them. Appraisals work on their own (template-based). When the company also has Performance
Management, a cycle can include the employee's goals in the final rating.

A template's sections and questions are JSON (validated in services.validate_sections);
launching a cycle copies the template and rating scale into the cycle, so later template
edits never change a launched cycle. Every workflow action is kept in AppraisalEvent,
including the scores in force when a finalized appraisal is reopened.
"""
import uuid

from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL


def _user_fk(related_name, **kw):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name=related_name, **kw)


# ── Performance Management ───────────────────────────────────────────────────

class PerformanceSettings(models.Model):
    """Company-wide defaults (one row per company schema). Percentages of the goal target:
    above review_threshold an achievement needs supporting evidence; above upper_limit it is
    refused; scoring_cap is the most achievement that counts towards an appraisal rating.
    Appraisal cycles may override each value."""
    review_threshold = models.DecimalField(max_digits=7, decimal_places=2, default=150)
    upper_limit      = models.DecimalField(max_digits=7, decimal_places=2, default=500)
    scoring_cap      = models.DecimalField(max_digits=7, decimal_places=2, default=120)
    updated_by = _user_fk('performance_settings_updated')
    updated_at = models.DateTimeField(auto_now=True)


class Goal(models.Model):
    MEASURE_NUMERIC, MEASURE_PERCENTAGE, MEASURE_YES_NO, MEASURE_MILESTONE = 'numeric', 'percentage', 'yes_no', 'milestone'
    MEASURE_CHOICES = [(MEASURE_NUMERIC, 'Numeric'), (MEASURE_PERCENTAGE, 'Percentage'),
                       (MEASURE_YES_NO, 'Yes / No'), (MEASURE_MILESTONE, 'Milestone')]
    STATUS_NOT_STARTED, STATUS_IN_PROGRESS, STATUS_COMPLETED = 'not_started', 'in_progress', 'completed'
    STATUS_OVERDUE, STATUS_CANCELLED = 'overdue', 'cancelled'
    STATUS_CHOICES = [(STATUS_NOT_STARTED, 'Not Started'), (STATUS_IN_PROGRESS, 'In Progress'),
                      (STATUS_COMPLETED, 'Completed'), (STATUS_OVERDUE, 'Overdue'), (STATUS_CANCELLED, 'Cancelled')]
    VERIFY_PENDING, VERIFY_VERIFIED = 'pending', 'verified'
    VERIFY_CHOICES = [(VERIFY_PENDING, 'Pending verification'), (VERIFY_VERIFIED, 'Verified')]

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee    = models.ForeignKey(USER, on_delete=models.CASCADE, related_name='performance_goals')
    cycle       = models.ForeignKey('AppraisalCycle', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='goals')
    title       = models.CharField(max_length=200)
    description = models.TextField(blank=True, default='')
    category    = models.CharField(max_length=100, blank=True, default='')
    start_date  = models.DateField()
    due_date    = models.DateField()
    measurement_type = models.CharField(max_length=20, choices=MEASURE_CHOICES, default=MEASURE_NUMERIC)
    target_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    actual_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)   # reported
    weightage    = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    # 0–100. Calculated from actual ÷ target for numeric / percentage goals; entered for
    # milestone (0–100) and yes/no (0 or 100) goals.
    progress     = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    # Manager / HR verification. verified_value is in the goal's own unit (the verified actual
    # for numeric / percentage goals, the verified progress for milestone / yes-no goals). Only
    # verified values count in appraisal ratings.
    verification_status = models.CharField(max_length=10, choices=VERIFY_CHOICES, default=VERIFY_PENDING)
    verified_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    verified_by    = _user_fk('performance_goals_verified')
    verified_at    = models.DateTimeField(null=True, blank=True)
    verification_note = models.TextField(blank=True, default='')      # reason for a correction
    status       = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_NOT_STARTED, db_index=True)
    evidence     = models.TextField(blank=True, default='')        # employee's supporting comments
    manager_feedback = models.TextField(blank=True, default='')
    assigned_by  = _user_fk('performance_goals_assigned')
    overdue_notified_at = models.DateTimeField(null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['due_date', 'title']
        indexes = [models.Index(fields=['employee', 'status'], name='perf_goal_emp_status_idx')]

    def __str__(self):
        return self.title


class GoalUpdate(models.Model):
    """One progress update — the goal's progress history."""
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    goal         = models.ForeignKey(Goal, on_delete=models.CASCADE, related_name='updates')
    progress     = models.DecimalField(max_digits=5, decimal_places=2)
    actual_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    comment      = models.TextField(blank=True, default='')
    created_by   = _user_fk('performance_goal_updates')
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class PerformanceFeedback(models.Model):
    TYPE_APPRECIATION, TYPE_IMPROVEMENT, TYPE_GENERAL = 'appreciation', 'improvement', 'general'
    TYPE_CHOICES = [(TYPE_APPRECIATION, 'Appreciation'), (TYPE_IMPROVEMENT, 'Improvement'), (TYPE_GENERAL, 'General')]

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient  = models.ForeignKey(USER, on_delete=models.CASCADE, related_name='performance_feedback_received')
    given_by   = _user_fk('performance_feedback_given')
    feedback_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_GENERAL)
    text       = models.TextField()
    visible_to_employee = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


# ── Appraisal Cycles ─────────────────────────────────────────────────────────

class RatingScale(models.Model):
    """min/max of the rating and the labelled bands, e.g.
    [{"label": "Outstanding", "min": 4.5, "max": 5}, …] — nothing is hard-coded."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name       = models.CharField(max_length=100)
    min_value  = models.DecimalField(max_digits=5, decimal_places=2, default=1)
    max_value  = models.DecimalField(max_digits=5, decimal_places=2, default=5)
    bands      = models.JSONField(default=list, blank=True)
    is_active  = models.BooleanField(default=True)
    created_by = _user_fk('performance_scales_created')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class ReviewTemplate(models.Model):
    """sections: [{"key", "title", "weightage", "questions": [{"key", "text", "type", "weightage",
    "mandatory"}]}]; question type is kpi | competency | rating | text."""
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name        = models.CharField(max_length=150)
    description = models.TextField(blank=True, default='')
    rating_scale = models.ForeignKey(RatingScale, on_delete=models.PROTECT, related_name='templates')
    sections    = models.JSONField(default=list, blank=True)
    is_active   = models.BooleanField(default=True)
    created_by  = _user_fk('performance_templates_created')
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class AppraisalCycle(models.Model):
    TYPE_CHOICES = [('monthly', 'Monthly'), ('quarterly', 'Quarterly'), ('half_yearly', 'Half-yearly'),
                    ('annual', 'Annual'), ('custom', 'Custom')]
    STATUS_DRAFT, STATUS_ACTIVE, STATUS_COMPLETED, STATUS_CANCELLED = 'draft', 'active', 'completed', 'cancelled'
    STATUS_CHOICES = [(STATUS_DRAFT, 'Draft'), (STATUS_ACTIVE, 'Active'), (STATUS_COMPLETED, 'Completed'),
                      (STATUS_CANCELLED, 'Cancelled')]
    FINAL_APPROVER, FINAL_HR, FINAL_NONE = 'reporting_approver', 'hr', 'none'
    FINAL_CHOICES = [(FINAL_APPROVER, 'Reporting approver (HR if none)'), (FINAL_HR, 'HR'), (FINAL_NONE, 'No final review')]

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name        = models.CharField(max_length=150)
    cycle_type  = models.CharField(max_length=20, choices=TYPE_CHOICES, default='annual')
    period_start = models.DateField()
    period_end   = models.DateField()
    template     = models.ForeignKey(ReviewTemplate, on_delete=models.PROTECT, null=True, blank=True,
                                     related_name='cycles')
    template_snapshot = models.JSONField(default=dict, blank=True)    # frozen at launch
    branches     = models.JSONField(default=list, blank=True)          # empty = every branch in scope
    departments  = models.JSONField(default=list, blank=True)          # empty = every department
    self_review_enabled = models.BooleanField(default=True)
    self_review_start    = models.DateField(null=True, blank=True)
    self_review_deadline = models.DateField(null=True, blank=True)
    manager_review_deadline = models.DateField(null=True, blank=True)
    final_review_deadline   = models.DateField(null=True, blank=True)
    final_reviewer = models.CharField(max_length=20, choices=FINAL_CHOICES, default=FINAL_APPROVER)
    requires_acknowledgement = models.BooleanField(default=True)
    # Final rating composition, % (must total 100): {"evaluation": .., "competencies": .., "goals": ..}
    score_weights = models.JSONField(default=dict, blank=True)
    # Achievement thresholds (% of target); empty = the company default (PerformanceSettings).
    goal_achievement_cap = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)  # scoring cap
    review_threshold     = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    upper_limit          = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    status      = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    launched_by = _user_fk('performance_cycles_launched')
    launched_at = models.DateTimeField(null=True, blank=True)
    closed_by   = _user_fk('performance_cycles_closed')
    closed_at   = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True, default='')
    created_by  = _user_fk('performance_cycles_created')
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-period_start', 'name']

    def __str__(self):
        return self.name


class Appraisal(models.Model):
    STAGE_SELF, STAGE_MANAGER, STAGE_FINAL = 'self_review', 'manager_review', 'final_review'
    STAGE_FINALIZED, STAGE_ACKNOWLEDGED, STAGE_CANCELLED = 'finalized', 'acknowledged', 'cancelled'
    STAGE_CHOICES = [(STAGE_SELF, 'Self Review'), (STAGE_MANAGER, 'Manager Review'), (STAGE_FINAL, 'Final Review'),
                     (STAGE_FINALIZED, 'Finalized'), (STAGE_ACKNOWLEDGED, 'Acknowledged'),
                     (STAGE_CANCELLED, 'Cancelled')]

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle      = models.ForeignKey(AppraisalCycle, on_delete=models.CASCADE, related_name='appraisals')
    employee   = models.ForeignKey(USER, on_delete=models.CASCADE, related_name='appraisals')
    manager    = _user_fk('appraisals_as_manager')            # copied from reporting_manager at launch
    final_reviewer = _user_fk('appraisals_as_final_reviewer')  # reporting_approver at launch; None = HR
    stage      = models.CharField(max_length=20, choices=STAGE_CHOICES, db_index=True)
    return_comment = models.TextField(blank=True, default='')  # latest return, shown to the reviewer it went back to
    self_submitted_at    = models.DateTimeField(null=True, blank=True)
    manager_submitted_at = models.DateTimeField(null=True, blank=True)
    evaluation_score   = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    competency_score   = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    goal_achievement   = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)   # %
    goal_score         = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    final_score        = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    final_label        = models.CharField(max_length=100, blank=True, default='')
    finalized_by = _user_fk('appraisals_finalized')
    finalized_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledgement_comment = models.TextField(blank=True, default='')
    reopen_count = models.PositiveSmallIntegerField(default=0)
    goal_snapshot = models.JSONField(default=list, blank=True)   # verified goal values frozen at finalization
    reminder_stage = models.CharField(max_length=20, blank=True, default='')   # last stage a deadline reminder was sent for
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['employee__full_name']
        constraints = [models.UniqueConstraint(fields=['cycle', 'employee'], name='perf_appraisal_cycle_employee_uniq')]


class AppraisalAnswer(models.Model):
    ROLE_SELF, ROLE_MANAGER, ROLE_FINAL = 'self', 'manager', 'final'
    ROLE_CHOICES = [(ROLE_SELF, 'Self'), (ROLE_MANAGER, 'Manager'), (ROLE_FINAL, 'Final reviewer')]

    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    appraisal    = models.ForeignKey(Appraisal, on_delete=models.CASCADE, related_name='answers')
    question_key = models.CharField(max_length=64)
    role         = models.CharField(max_length=10, choices=ROLE_CHOICES)
    rating       = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    comment      = models.TextField(blank=True, default='')
    updated_by   = _user_fk('appraisal_answers')
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['appraisal', 'question_key', 'role'],
                                               name='perf_answer_question_role_uniq')]


class AppraisalEvent(models.Model):
    """Append-only workflow history (submissions, returns, finalization, reopening — with the
    scores in force at that moment)."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    appraisal  = models.ForeignKey(Appraisal, on_delete=models.CASCADE, related_name='events')
    action     = models.CharField(max_length=30)
    from_stage = models.CharField(max_length=20, blank=True, default='')
    to_stage   = models.CharField(max_length=20, blank=True, default='')
    comment    = models.TextField(blank=True, default='')
    data       = models.JSONField(default=dict, blank=True)
    actor      = _user_fk('appraisal_events')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
