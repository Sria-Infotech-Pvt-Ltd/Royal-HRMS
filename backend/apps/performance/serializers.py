from rest_framework import serializers

from .models import Goal, PerformanceReview, ReviewCycle


class ReviewCycleSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ReviewCycle
        fields = [
            'id', 'name', 'period_start', 'period_end',
            'self_review_due', 'manager_review_due', 'status',
            'created_at', 'updated_at',
        ]


class ReviewCycleCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ReviewCycle
        fields = ['name', 'period_start', 'period_end', 'self_review_due', 'manager_review_due']

    def validate(self, attrs):
        if attrs['period_end'] <= attrs['period_start']:
            raise serializers.ValidationError({'period_end': 'Must be after the period start.'})
        if attrs['self_review_due'] > attrs['period_end']:
            raise serializers.ValidationError({'self_review_due': 'Must be on or before the period end.'})
        if attrs['manager_review_due'] < attrs['self_review_due']:
            raise serializers.ValidationError({'manager_review_due': 'Must be on or after the self-review due date.'})
        return attrs


class GoalSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)

    class Meta:
        model  = Goal
        fields = [
            'id', 'employee', 'employee_name', 'cycle', 'title', 'description',
            'target_metric', 'due_date', 'status', 'weight_percent',
            'self_rating', 'outcome_measure', 'evidence_reference', 'self_comments',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'employee', 'employee_name', 'cycle', 'created_at', 'updated_at']


class GoalCreateSerializer(serializers.ModelSerializer):
    """Used by the employee's own goal create/update endpoints
    (MyGoalsView, MyGoalDetailView) — both already scope to
    `employee=request.user`, so the self-review fields here are only ever
    writable by the goal's own employee, matching the mockup's per-goal
    self-review sub-cards. `weight_percent` is included so an HR-driven
    goal-setting flow can set it later, but nothing in this app currently
    writes it from an admin surface."""
    class Meta:
        model  = Goal
        fields = [
            'title', 'description', 'target_metric', 'due_date', 'status', 'weight_percent',
            'self_rating', 'outcome_measure', 'evidence_reference', 'self_comments',
        ]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Title is required.')
        return value


class PerformanceReviewSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)
    cycle_name    = serializers.CharField(source='cycle.name', read_only=True)
    cycle_self_review_due    = serializers.DateField(source='cycle.self_review_due', read_only=True)
    cycle_manager_review_due = serializers.DateField(source='cycle.manager_review_due', read_only=True)
    manager_name  = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    activity_history = serializers.SerializerMethodField()

    class Meta:
        model  = PerformanceReview
        fields = [
            'id', 'employee', 'employee_name', 'employee_code', 'cycle', 'cycle_name',
            'cycle_self_review_due', 'cycle_manager_review_due',
            'metric_reference', 'what_changed', 'key_strengths', 'development_areas',
            'support_needed', 'next_cycle_goal', 'self_rating', 'self_submitted_at',
            'manager', 'manager_name', 'manager_rating', 'manager_notes', 'manager_submitted_at',
            'manager_development_plan', 'manager_next_checkin', 'returned_at', 'return_reason',
            'hr_calibrated_at', 'final_rating', 'calibration_note', 'published_at', 'acknowledged_at',
            'acknowledgement_comment',
            'status', 'status_display', 'activity_history', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'employee', 'employee_name', 'employee_code', 'cycle', 'cycle_name',
            'cycle_self_review_due', 'cycle_manager_review_due',
            'self_submitted_at', 'manager', 'manager_name', 'manager_submitted_at',
            'manager_development_plan', 'manager_next_checkin', 'returned_at', 'return_reason',
            'hr_calibrated_at', 'final_rating', 'calibration_note', 'published_at', 'acknowledged_at',
            'acknowledgement_comment',
            'status', 'status_display', 'activity_history', 'created_at', 'updated_at',
        ]

    # What the review's own employee may NOT see before HR publishes the
    # outcome: the manager's assessment and HR's calibrated rating. (The
    # artifact's rule: "Manager notes and calibrated ratings stay hidden until
    # the outcome is published".) Applied only when the requester is the
    # employee; the reporting manager and HR always see everything.
    _HIDDEN_FROM_EMPLOYEE_UNTIL_PUBLISHED = (
        'manager_rating', 'manager_notes', 'manager_development_plan', 'manager_next_checkin',
        'final_rating', 'calibration_note',
    )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request and request.user.pk == instance.employee_id and not instance.published_at:
            for field in self._HIDDEN_FROM_EMPLOYEE_UNTIL_PUBLISHED:
                data[field] = None if field == 'manager_next_checkin' else ''
        return data

    def get_manager_name(self, obj: PerformanceReview) -> str:
        return obj.manager.full_name if obj.manager_id else ''

    def get_activity_history(self, obj: PerformanceReview) -> list:
        """Lightweight, derived-only activity feed — no separate audit
        model, just the timestamped milestones already on the cycle and
        this review, in chronological order. Raw ISO timestamps are sent
        as-is; the frontend formats them (see formatDate/formatDateTime).

        "Draft saved" has no dedicated timestamp field of its own — it's
        derived from `updated_at` whenever the review has been edited since
        the cycle opened but not yet submitted, so an in-progress draft
        shows a real "last saved" moment instead of nothing."""
        entries = [
            {'label': 'Cycle opened', 'actor': 'HR Operations', 'at': obj.cycle.created_at,
             'note': 'Goals and weights agreed'},
        ]
        if not obj.self_submitted_at and obj.updated_at > obj.cycle.created_at:
            entries.append({'label': 'Draft saved', 'actor': obj.employee.full_name, 'at': obj.updated_at,
                             'note': 'Self-review remains editable'})
        if obj.self_submitted_at:
            entries.append({'label': 'Self-review submitted', 'actor': obj.employee.full_name, 'at': obj.self_submitted_at,
                             'note': 'Submitted for manager review'})
        if obj.returned_at:
            entries.append({'label': 'Returned for changes', 'actor': obj.manager.full_name if obj.manager_id else 'Manager', 'at': obj.returned_at,
                            'note': obj.return_reason})
        if obj.manager_submitted_at:
            entries.append({'label': 'Manager review submitted', 'actor': obj.manager.full_name if obj.manager_id else 'Manager', 'at': obj.manager_submitted_at,
                             'note': 'Submitted to HR for calibration'})
        if obj.hr_calibrated_at:
            entries.append({'label': 'HR calibration completed', 'actor': 'HR Operations', 'at': obj.hr_calibrated_at,
                             'note': 'Final rating confirmed'})
        if obj.published_at:
            entries.append({'label': 'Outcome published', 'actor': 'HR Operations', 'at': obj.published_at,
                             'note': 'Visible to employee for acknowledgement'})
        if obj.acknowledged_at:
            entries.append({'label': 'Outcome acknowledged', 'actor': obj.employee.full_name, 'at': obj.acknowledged_at,
                             'note': 'Review cycle complete'})
        # Newest first — matches the reference "Activity history" layout
        # (most recent milestone, e.g. a draft save, listed above "Cycle opened").
        entries.sort(key=lambda e: e['at'], reverse=True)
        return entries


class SelfReviewSaveSerializer(serializers.ModelSerializer):
    class Meta:
        model  = PerformanceReview
        fields = [
            'metric_reference', 'what_changed', 'key_strengths',
            'development_areas', 'support_needed', 'next_cycle_goal', 'self_rating',
        ]


class ManagerReviewSaveSerializer(serializers.ModelSerializer):
    class Meta:
        model  = PerformanceReview
        fields = ['manager_rating', 'manager_notes', 'manager_development_plan', 'manager_next_checkin']


class StartAppraisalSerializer(serializers.Serializer):
    """Who HR opens appraisals for: everyone, the people of some branches, or a chosen list of employees."""
    mode         = serializers.ChoiceField(choices=['all', 'branch', 'employees'])
    branches     = serializers.ListField(child=serializers.CharField(max_length=100), required=False, default=list, max_length=200)
    employee_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=2000)
    dry_run      = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        if attrs['mode'] == 'branch' and not attrs['branches']:
            raise serializers.ValidationError('Choose at least one branch.')
        if attrs['mode'] == 'employees' and not attrs['employee_ids']:
            raise serializers.ValidationError('Choose at least one employee.')
        return attrs
