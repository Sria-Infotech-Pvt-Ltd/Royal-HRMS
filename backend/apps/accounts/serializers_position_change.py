"""Input checks and output shapes of the position change API (views_position_change*.py)."""
from __future__ import annotations

import os

from rest_framework import serializers

from apps.accounts.models import (
    OrgUnit, Position, PositionChangeApprover, PositionChangeDocument, PositionChangeHistory, PositionChangeRequest,
    PositionChangeSettings, PositionDirectEditor, User,
)
from apps.accounts.services_approver_assignment import REPORTING_MANAGER_IS_AUTOMATIC
from apps.accounts.services_position_change_rules import MAX_COMMENTS_LENGTH, MAX_REASON_LENGTH
from apps.accounts.services_position_editors import EDITOR_PERMISSION
from apps.branch.models import Branch
from core.file_validation import validate_file_content
from core.permissions import has_perm

_ACTIVE_POSITIONS = Position.objects.select_related('org_unit', 'job_template').filter(is_active=True)


class PositionChangeWriteSerializer(serializers.Serializer):
    """What the raiser may fill in. Everything is optional here: a draft may be incomplete, submitting checks the rest.
    `new_org_unit` is never stored (the department always follows the position); it is only compared with the position. The reporting
    manager is not a choice either: it follows the new position in the organisation chart."""
    new_position = serializers.PrimaryKeyRelatedField(
        queryset=_ACTIVE_POSITIONS, required=False, allow_null=True, error_messages={'does_not_exist': 'Choose an active position.'})
    new_org_unit = serializers.PrimaryKeyRelatedField(
        queryset=OrgUnit.objects.filter(is_active=True), required=False, allow_null=True, error_messages={'does_not_exist': 'Choose an active department.'})
    change_type = serializers.ChoiceField(choices=PositionChangeRequest.TYPE_CHOICES, required=False, allow_blank=True)
    effective_date = serializers.DateField(required=False, allow_null=True, error_messages={'invalid': 'Enter the effective date as YYYY-MM-DD.'})
    reason = serializers.CharField(required=False, allow_blank=True, max_length=MAX_REASON_LENGTH)
    comments = serializers.CharField(required=False, allow_blank=True, max_length=MAX_COMMENTS_LENGTH)
    override_reason = serializers.CharField(required=False, allow_blank=True, max_length=MAX_REASON_LENGTH)

    def validate(self, attrs: dict) -> dict:
        if self.initial_data.get('new_reporting_manager'):
            raise serializers.ValidationError({'new_reporting_manager': REPORTING_MANAGER_IS_AUTOMATIC})
        unit, position = attrs.pop('new_org_unit', None), attrs.get('new_position')
        if unit is not None and position is not None and position.org_unit_id != unit.pk:
            raise serializers.ValidationError({'new_org_unit': f'"{position.title}" does not belong to {unit.name}. Choose a position of that department.'})
        return attrs


class PositionChangeDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = PositionChangeDocument
        fields = ['id', 'file', 'file_name', 'file_size', 'created_at']
        read_only_fields = ['id', 'file_name', 'file_size', 'created_at']
        extra_kwargs = {'file': {'write_only': True}}

    def validate_file(self, value):
        if not getattr(value, 'name', None) or value.size == 0:
            raise serializers.ValidationError('The file is empty.')
        if value.content_type not in PositionChangeDocument.ALLOWED_MIME_TYPES:
            raise serializers.ValidationError('Only PDF, JPG and PNG files are allowed.')
        if value.size > PositionChangeDocument.MAX_FILE_SIZE:
            raise serializers.ValidationError('The file is larger than 5 MB.')
        content_error = validate_file_content(value, value.content_type)
        if content_error:
            raise serializers.ValidationError(content_error)
        value.name = os.path.basename(value.name).strip()[-150:]
        return value


class PositionChangeHistorySerializer(serializers.ModelSerializer):
    change_type_display = serializers.CharField(source='get_change_type_display', read_only=True)
    final_status_display = serializers.CharField(source='get_final_status_display', read_only=True)
    is_scheduled = serializers.SerializerMethodField()

    class Meta:
        model = PositionChangeHistory
        fields = [
            'id', 'request_number', 'previous_position', 'new_position', 'previous_department', 'new_department', 'change_type',
            'change_type_display', 'requested_by_name', 'decided_by_name', 'requested_at', 'decided_at', 'effective_date', 'reason',
            'final_status', 'final_status_display', 'is_scheduled',
        ]
        read_only_fields = fields

    def get_is_scheduled(self, row: PositionChangeHistory) -> bool:
        return row.final_status == PositionChangeRequest.STATUS_APPROVED and row.request.is_scheduled


class PositionChangeSettingsSerializer(serializers.ModelSerializer):
    max_backdate_days = serializers.IntegerField(min_value=0, max_value=PositionChangeSettings.MAX_BACKDATE_LIMIT)

    class Meta:
        model = PositionChangeSettings
        fields = ['max_backdate_days', 'can_admin_raise', 'updated_at']
        read_only_fields = ['updated_at']


class PositionChangeApproverSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True, login_disabled=False), write_only=True)
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), required=False, allow_null=True, write_only=True)
    name = serializers.CharField(source='user.full_name', read_only=True)
    employee_id = serializers.CharField(source='user.employee_id', read_only=True)
    branch_name = serializers.SerializerMethodField()

    class Meta:
        model = PositionChangeApprover
        fields = ['id', 'user', 'branch', 'name', 'employee_id', 'branch_name', 'created_at']
        read_only_fields = ['id', 'created_at']
        validators = []  # a repeated pair is answered by the view in plain words

    def get_branch_name(self, row: PositionChangeApprover) -> str | None:
        return row.branch.branch_name if row.branch_id else None


class PositionDirectEditorSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True, login_disabled=False), write_only=True)
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), required=False, allow_null=True, write_only=True)
    name = serializers.CharField(source='user.full_name', read_only=True)
    employee_id = serializers.CharField(source='user.employee_id', read_only=True)
    branch_name = serializers.CharField(source='branch.branch_name', read_only=True, default=None)
    granted_by_name = serializers.CharField(source='granted_by.full_name', read_only=True, default=None)
    is_effective = serializers.SerializerMethodField()

    class Meta:
        model = PositionDirectEditor
        fields = ['id', 'user', 'branch', 'name', 'employee_id', 'branch_name', 'granted_by_name', 'is_effective', 'created_at']
        read_only_fields = ['id', 'created_at']
        validators = []  # a repeated pair is answered by the view in plain words

    def get_is_effective(self, row: PositionDirectEditor) -> bool:
        """False once the person was deactivated or disabled, or may no longer edit employees: the right then does nothing."""
        return row.user.is_available and has_perm(row.user, EDITOR_PERMISSION)
