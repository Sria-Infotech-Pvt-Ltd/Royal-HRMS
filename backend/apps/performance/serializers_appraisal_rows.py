"""One line per appraisal for the HR Review Queue and the approval queue (HR and approvers only). The full appraisal is
fetched per review when a row is opened (serializers_appraisal.AppraisalReviewSerializer)."""
from rest_framework import serializers

from apps.performance.models import PerformanceReview
from apps.performance.services_appraisal_dashboard import is_overdue
from apps.performance.services_appraisal_events import reviewer_of
from apps.performance.services_appraisal_outcome import pending_decisions
from core.person_photos import photo_url_of


class AppraisalRowSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)
    employee_department = serializers.CharField(source='employee.department', read_only=True)
    employee_designation = serializers.CharField(source='employee.designation', read_only=True)
    employee_type = serializers.CharField(source='employee.employee_type', read_only=True)
    employee_branch = serializers.SerializerMethodField()
    cycle_name = serializers.CharField(source='cycle.name', read_only=True)
    manager_name = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    is_overdue = serializers.SerializerMethodField()
    pending_decisions = serializers.SerializerMethodField()
    has_disagreement = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model = PerformanceReview
        fields = [
            'id', 'employee', 'employee_name', 'profile_photo_url', 'employee_code', 'employee_department', 'employee_designation',
            'employee_type', 'employee_branch', 'cycle', 'cycle_name', 'manager', 'manager_name', 'status',
            'status_display', 'self_rating', 'self_score', 'manager_rating', 'manager_score', 'final_rating',
            'final_score', 'increment_decision', 'promotion_decision', 'is_overdue', 'pending_decisions',
            'has_disagreement', 'self_submitted_at', 'manager_submitted_at', 'hr_calibrated_at', 'published_at',
            'acknowledged_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_profile_photo_url(self, obj):
        return photo_url_of(obj.employee, self.context.get('request'))

    def get_employee_branch(self, obj) -> str:
        branch = obj.employee.branch_fk
        return getattr(branch, 'branch_name', '') if branch is not None else (obj.employee.branch or '')

    def get_manager_name(self, obj) -> str:
        reviewer = reviewer_of(obj)
        return reviewer.full_name if reviewer is not None else ''

    def get_is_overdue(self, obj) -> bool:
        return is_overdue(obj)

    def get_pending_decisions(self, obj) -> list:
        return pending_decisions(obj)

    def get_has_disagreement(self, obj) -> bool:
        return obj.disagreement_raised_at is not None


ROW_RELATIONS = ('employee', 'employee__branch_fk', 'employee__reporting_manager', 'cycle', 'manager')
