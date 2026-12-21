"""Input checks for appraisal set-up and entry: cycles, goals (assigned by HR or the reviewer, progressed by the
employee, rated by the reviewer), the self and manager review forms, rating scales and review templates.

Ratings are checked against the review's own rating scale (the model fields' fixed 1-5 choices are not used here, so a
configured scale applies), and every amount and percentage is bounded.
"""
from decimal import Decimal

from rest_framework import serializers

from apps.performance.models import Goal, PerformanceReview, RatingScale, ReviewCycle, ReviewTemplate
from apps.performance.serializers import ManagerReviewSaveSerializer, SelfReviewSaveSerializer
from apps.performance.services_appraisal_scoring import (
    GOALS_SECTION, OVERALL_SECTION, points_problem, rating_problem, sections_problem,
)

_DATE_ORDER = (
    ('self_review_due', 'manager_review_due', 'Must be on or after the self-review due date.'),
    ('manager_review_due', 'hr_calibration_due', 'Must be on or after the manager review due date.'),
    ('hr_calibration_due', 'publication_date', 'Must be on or after the HR calibration due date.'),
    ('manager_review_due', 'publication_date', 'Must be on or after the manager review due date.'),
)


def _rating_field():
    return serializers.CharField(max_length=1, required=False, allow_blank=True)


class _ScaleRatingMixin:
    """Validates rating fields against the scale passed in the serializer context."""
    rating_fields: tuple = ()

    def validate(self, attrs):
        attrs = super().validate(attrs)
        for name in self.rating_fields:
            problem = rating_problem(attrs.get(name), self.context.get('scale'))
            if problem:
                raise serializers.ValidationError({name: problem})
        return attrs


class CycleWriteSerializer(serializers.ModelSerializer):
    departments = serializers.ListField(child=serializers.CharField(max_length=100), required=False)
    employee_types = serializers.ListField(child=serializers.CharField(max_length=50), required=False)
    template = serializers.PrimaryKeyRelatedField(
        queryset=ReviewTemplate.objects.filter(is_active=True), allow_null=True, required=False,
    )
    min_service_days = serializers.IntegerField(min_value=0, max_value=3650, required=False)

    class Meta:
        model = ReviewCycle
        fields = [
            'name', 'period_start', 'period_end', 'self_review_due', 'manager_review_due', 'hr_calibration_due',
            'publication_date', 'cycle_type', 'branches', 'departments', 'employee_types', 'selected_employees',
            'min_service_days', 'template', 'requires_final_approval', 'allow_qualitative_review',
            'allow_disagreement',
        ]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Name is required.')
        return value

    def validate(self, attrs):
        merged = {name: getattr(self.instance, name) for name in self.Meta.fields if self.instance} | attrs
        if merged['period_end'] <= merged['period_start']:
            raise serializers.ValidationError({'period_end': 'Must be after the period start.'})
        if merged['self_review_due'] > merged['period_end']:
            raise serializers.ValidationError({'self_review_due': 'Must be on or before the period end.'})
        for earlier, later, message in _DATE_ORDER:
            if merged.get(earlier) and merged.get(later) and merged[later] < merged[earlier]:
                raise serializers.ValidationError({later: message})
        allowed = self.context.get('employee_in_scope')
        for person in attrs.get('selected_employees') or []:
            if allowed is not None and not allowed(person):
                raise serializers.ValidationError({'selected_employees': 'You can only select employees you manage.'})
        return attrs


class GoalAssignSerializer(serializers.ModelSerializer):
    """KRA / KPI as HR or the reviewer assigns it."""
    weight_percent = serializers.IntegerField(min_value=0, max_value=100, required=False, allow_null=True)

    class Meta:
        model = Goal
        fields = ['kra_name', 'title', 'description', 'target_metric', 'measurement_method', 'weight_percent',
                  'start_date', 'due_date', 'status']

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Enter the KPI.')
        return value

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        due = attrs.get('due_date', getattr(self.instance, 'due_date', None))
        if start and due and due < start:
            raise serializers.ValidationError({'due_date': 'The target completion date must be after the start date.'})
        return attrs


class GoalProgressSerializer(_ScaleRatingMixin, serializers.ModelSerializer):
    """What the employee records against an assigned goal: progress, achievement, self-rating and evidence."""
    rating_fields = ('self_rating',)
    self_rating = _rating_field()
    completion_percent = serializers.IntegerField(min_value=0, max_value=100, required=False, allow_null=True)

    class Meta:
        model = Goal
        fields = ['actual_achievement', 'completion_percent', 'status', 'self_rating', 'outcome_measure',
                  'evidence_reference', 'self_comments']


class GoalManagerRatingSerializer(_ScaleRatingMixin, serializers.ModelSerializer):
    rating_fields = ('manager_rating',)
    manager_rating = _rating_field()

    class Meta:
        model = Goal
        fields = ['manager_rating', 'manager_comments']


class AppraisalSelfSaveSerializer(_ScaleRatingMixin, SelfReviewSaveSerializer):
    rating_fields = ('self_rating',)
    self_rating = _rating_field()

    class Meta(SelfReviewSaveSerializer.Meta):
        model = PerformanceReview
        fields = SelfReviewSaveSerializer.Meta.fields + ['key_achievements', 'employee_comments']


class AppraisalManagerSaveSerializer(_ScaleRatingMixin, ManagerReviewSaveSerializer):
    rating_fields = ('manager_rating',)
    manager_rating = _rating_field()
    proposed_increment_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0.01'), max_value=Decimal('100'), required=False,
        allow_null=True,
    )
    proposed_increment_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal('0.01'), required=False, allow_null=True,
    )

    class Meta(ManagerReviewSaveSerializer.Meta):
        model = PerformanceReview
        fields = ManagerReviewSaveSerializer.Meta.fields + [
            'manager_strengths', 'manager_improvement_areas', 'manager_training_recommendation', 'manager_remarks',
            'recommend_increment', 'proposed_increment_percent', 'proposed_increment_amount', 'recommend_promotion',
            'proposed_designation', 'recommend_pip',
        ]


class RatingScaleSerializer(serializers.ModelSerializer):
    class Meta:
        model = RatingScale
        fields = ['id', 'code', 'name', 'points', 'allow_not_applicable', 'is_active']
        read_only_fields = ['id']

    def validate_code(self, value):
        value = value.strip().upper().replace(' ', '_')
        if not value:
            raise serializers.ValidationError('Enter a code.')
        return value

    def validate_points(self, value):
        problem = points_problem(value)
        if problem:
            raise serializers.ValidationError(problem)
        return sorted(value, key=lambda point: point['value'])


class ReviewTemplateSerializer(serializers.ModelSerializer):
    rating_scale_name = serializers.CharField(source='rating_scale.name', read_only=True)
    departments = serializers.ListField(child=serializers.CharField(max_length=100), required=False)
    designations = serializers.ListField(child=serializers.CharField(max_length=100), required=False)
    employee_types = serializers.ListField(child=serializers.CharField(max_length=50), required=False)

    class Meta:
        model = ReviewTemplate
        fields = ['id', 'code', 'name', 'rating_scale', 'rating_scale_name', 'sections', 'is_active', 'departments',
                  'designations', 'employee_types', 'requires_goals']
        read_only_fields = ['id', 'rating_scale_name']

    def validate_code(self, value):
        value = value.strip().upper().replace(' ', '_')
        if not value:
            raise serializers.ValidationError('Enter a code.')
        return value

    def validate_sections(self, value):
        if not isinstance(value, list) or not all(isinstance(section, dict) for section in value):
            raise serializers.ValidationError('Sections must be a list.')
        for section in value:
            weight = section.get('weight') or 0
            if not isinstance(weight, int) or weight < 0:
                raise serializers.ValidationError('Each section weightage must be a whole number of 0 or more.')
            if weight and section.get('key') not in (GOALS_SECTION, OVERALL_SECTION):
                raise serializers.ValidationError('Only the Goals and Overall rating sections can carry a weightage.')
        problem = sections_problem(value)
        if problem:
            raise serializers.ValidationError(problem)
        return value
