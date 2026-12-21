"""The appraisal as each person may see it.

Extends the original PerformanceReviewSerializer (same fields, same derived history for reviews that predate the
activity log) with the workflow fields, scores, rating category, allowed actions and, where the viewer may see them,
compensation figures. What is hidden depends on who is looking (services_appraisal_actions.viewer_role):
- the employee never sees confidential remarks or recommendations, sees the manager's and HR's evaluation only once
  published, and sees an increment or promotion only when it was approved;
- the reviewer does not see HR's internal remarks, the approver's remarks or salary figures;
- HR and approvers in scope see everything.
"""
from decimal import Decimal

from django.core.exceptions import FieldDoesNotExist
from django.db import models
from rest_framework import serializers

from apps.performance.models import PerformanceReview
from apps.performance.models_appraisal import DECISION_APPROVED
from apps.performance.serializers import GoalSerializer, PerformanceReviewSerializer
from apps.performance.serializers_appraisal_parts import (
    attachment_rows, event_rows, rating_scale_data, review_goals,
)
from apps.performance.services_appraisal_actions import (
    ROLE_APPROVER, ROLE_EMPLOYEE, ROLE_HR, ROLE_REVIEWER, allowed_actions, may_see_compensation, viewer_role,
)
from apps.performance.services_appraisal_dashboard import is_overdue, previous_appraisals
from apps.performance.services_appraisal_outcome import compensation_figures, pending_decisions
from apps.performance.services_appraisal_scoring import (
    category_for, goals_required, scale_for, section_weights, template_for,
)

CONFIDENTIAL = (
    'calibration_note', 'manager_remarks', 'hr_internal_remarks', 'approval_remarks', 'recommend_increment',
    'proposed_increment_percent', 'proposed_increment_amount', 'recommend_promotion', 'proposed_designation',
    'recommend_pip', 'hr_increment_percent', 'hr_increment_amount', 'hr_recommend_promotion',
    'hr_proposed_designation', 'manager_returned_at', 'manager_return_reason', 'calibrated_by_name',
    'approved_by_name', 'pending_decisions', 'cancel_reason', 'previous_appraisals',
)
UNTIL_PUBLISHED = (
    'manager_rating', 'manager_notes', 'manager_development_plan', 'manager_next_checkin', 'manager_strengths',
    'manager_improvement_areas', 'manager_training_recommendation', 'manager_score', 'final_rating', 'final_score',
    'rating_category', 'hr_training_recommendation', 'approved_at',
)
INCREMENT_FIELDS = ('increment_decision', 'approved_increment_percent', 'approved_increment_amount',
                    'increment_effective_date')
PROMOTION_FIELDS = ('promotion_decision', 'approved_designation')
REVIEWER_HIDDEN = ('hr_internal_remarks', 'approval_remarks', 'previous_appraisals')

_EXTRA_FIELDS = [
    'cycle_type', 'cycle_hr_calibration_due', 'cycle_publication_date', 'cycle_allow_disagreement',
    'cycle_requires_final_approval', 'employee_department', 'employee_designation', 'employee_type',
    'employee_branch', 'template', 'template_name', 'self_draft_saved_at', 'key_achievements', 'employee_comments',
    'self_score', 'manager_strengths', 'manager_improvement_areas', 'manager_training_recommendation',
    'manager_remarks', 'recommend_increment', 'proposed_increment_percent', 'proposed_increment_amount',
    'recommend_promotion', 'proposed_designation', 'recommend_pip', 'manager_score', 'manager_returned_at',
    'manager_return_reason', 'final_score', 'calibrated_by_name', 'hr_increment_percent', 'hr_increment_amount',
    'hr_recommend_promotion', 'hr_proposed_designation', 'hr_training_recommendation', 'hr_internal_remarks',
    'approved_at', 'approved_by_name', 'approval_remarks', 'increment_decision', 'approved_increment_percent',
    'approved_increment_amount', 'increment_effective_date', 'promotion_decision', 'approved_designation',
    'published_by_name', 'disagreement_raised_at', 'disagreement_remarks', 'cancelled_at', 'cancel_reason',
    'rating_scale', 'section_weights', 'goals_required', 'rating_category', 'is_overdue', 'pending_decisions',
    'compensation', 'allowed_actions', 'viewer_role', 'goals', 'attachments', 'previous_appraisals',
]


def _plain(row: dict | None) -> dict | None:
    """Money and scores as strings, like every DecimalField the API returns."""
    if row is None:
        return None
    return {key: str(value) if isinstance(value, Decimal) else value for key, value in row.items()}


def _name(user) -> str:
    return user.full_name if user is not None else ''


def _blank(field: str, value):
    """The empty value of a hidden field: '' for text, False / [] for flags and lists, null for dates and numbers."""
    if isinstance(value, bool):
        return False
    if isinstance(value, list):
        return []
    try:
        model_field = PerformanceReview._meta.get_field(field)
    except FieldDoesNotExist:
        return '' if isinstance(value, str) else None
    return '' if isinstance(model_field, (models.CharField, models.TextField)) else None


class AppraisalReviewSerializer(PerformanceReviewSerializer):
    cycle_type = serializers.CharField(source='cycle.cycle_type', read_only=True)
    cycle_hr_calibration_due = serializers.DateField(source='cycle.hr_calibration_due', read_only=True)
    cycle_publication_date = serializers.DateField(source='cycle.publication_date', read_only=True)
    cycle_allow_disagreement = serializers.BooleanField(source='cycle.allow_disagreement', read_only=True)
    cycle_requires_final_approval = serializers.BooleanField(source='cycle.requires_final_approval', read_only=True)
    employee_department = serializers.CharField(source='employee.department', read_only=True)
    employee_designation = serializers.CharField(source='employee.designation', read_only=True)
    employee_type = serializers.CharField(source='employee.employee_type', read_only=True)
    employee_branch = serializers.SerializerMethodField()
    template_name = serializers.SerializerMethodField()
    calibrated_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    published_by_name = serializers.SerializerMethodField()
    rating_scale = serializers.SerializerMethodField()
    section_weights = serializers.SerializerMethodField()
    goals_required = serializers.SerializerMethodField()
    rating_category = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    pending_decisions = serializers.SerializerMethodField()
    compensation = serializers.SerializerMethodField()
    allowed_actions = serializers.SerializerMethodField()
    viewer_role = serializers.SerializerMethodField()
    goals = serializers.SerializerMethodField()
    attachments = serializers.SerializerMethodField()
    previous_appraisals = serializers.SerializerMethodField()

    class Meta(PerformanceReviewSerializer.Meta):
        model = PerformanceReview
        fields = PerformanceReviewSerializer.Meta.fields + _EXTRA_FIELDS
        read_only_fields = fields

    def _user(self):
        request = self.context.get('request')
        return getattr(request, 'user', None)

    def _role(self, obj) -> str:
        cache = self.context.setdefault('_roles', {})
        if obj.pk not in cache:
            user = self._user()
            cache[obj.pk] = viewer_role(user, obj) if user is not None and user.is_authenticated else ROLE_EMPLOYEE
        return cache[obj.pk]

    def get_employee_branch(self, obj) -> str:
        branch = obj.employee.branch_fk
        return getattr(branch, 'branch_name', '') if branch is not None else (obj.employee.branch or '')

    def get_template_name(self, obj) -> str:
        template = template_for(obj)
        return template.name if template is not None else ''

    def get_calibrated_by_name(self, obj) -> str:
        return _name(obj.calibrated_by)

    def get_approved_by_name(self, obj) -> str:
        return _name(obj.approved_by)

    def get_published_by_name(self, obj) -> str:
        return _name(obj.published_by)

    def get_rating_scale(self, obj) -> dict | None:
        return rating_scale_data(scale_for(obj), with_increments=self._role(obj) != ROLE_EMPLOYEE)

    def get_section_weights(self, obj) -> dict:
        goals_weight, overall_weight = section_weights(template_for(obj))
        return {'goals': goals_weight, 'overall_rating': overall_weight}

    def get_goals_required(self, obj) -> bool:
        return goals_required(obj)

    def get_rating_category(self, obj) -> dict | None:
        score = obj.final_score if obj.final_score is not None else obj.manager_score
        category = category_for(score, scale_for(obj))
        if category is not None and self._role(obj) == ROLE_EMPLOYEE:
            # The suggested increment range is HR guidance, never shown to the employee (as in get_rating_scale).
            return {'value': category['value'], 'label': category['label']}
        return category

    def get_is_overdue(self, obj) -> bool:
        return is_overdue(obj)

    def get_pending_decisions(self, obj) -> list:
        return pending_decisions(obj)

    def get_compensation(self, obj) -> dict | None:
        user = self._user()
        if user is None or not user.is_authenticated or not may_see_compensation(user, obj):
            return None
        return _plain(compensation_figures(obj))

    def get_allowed_actions(self, obj) -> dict:
        user = self._user()
        return allowed_actions(user, obj) if user is not None and user.is_authenticated else {}

    def get_viewer_role(self, obj) -> str:
        return self._role(obj)

    def get_goals(self, obj) -> list:
        hide_manager = self._role(obj) == ROLE_EMPLOYEE and not obj.published_at
        return GoalSerializer(review_goals(obj), many=True, context={'hide_manager': hide_manager}).data

    def get_attachments(self, obj) -> list:
        return attachment_rows(obj)

    def get_previous_appraisals(self, obj) -> list:
        if self._role(obj) not in (ROLE_HR, ROLE_APPROVER):
            return []
        return [_plain(row) for row in previous_appraisals(obj)]

    def get_activity_history(self, obj) -> list:
        legacy = super().get_activity_history(obj)
        return event_rows(obj, legacy, include_internal=self._role(obj) != ROLE_EMPLOYEE)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        role = self._role(instance)
        hidden = set()
        if role not in (ROLE_HR, ROLE_APPROVER, ROLE_REVIEWER):
            hidden.update(CONFIDENTIAL)
            if not instance.published_at:
                hidden.update(UNTIL_PUBLISHED)
            if not instance.published_at or instance.increment_decision != DECISION_APPROVED:
                hidden.update(INCREMENT_FIELDS)
            if not instance.published_at or instance.promotion_decision != DECISION_APPROVED:
                hidden.update(PROMOTION_FIELDS)
        elif role == ROLE_REVIEWER:
            hidden.update(REVIEWER_HIDDEN)
        for field in hidden:
            if field in data:
                data[field] = _blank(field, data[field])
        return data
