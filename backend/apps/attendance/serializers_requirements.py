"""Request and response shapes for the "requirements before marking attendance" endpoints."""
from rest_framework import serializers

from apps.attendance.models import AttendanceRequirementWaiver


class RequirementSettingInputSerializer(serializers.Serializer):
    key = serializers.CharField(max_length=40)
    mode = serializers.CharField(max_length=10)
    blockFrom = serializers.DateField(required=False, allow_null=True, default=None)
    deadline = serializers.DateField(required=False, allow_null=True, default=None)


class RequirementSettingsWriteSerializer(serializers.Serializer):
    items = RequirementSettingInputSerializer(many=True, allow_empty=False)


class CustomRequirementSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=120)
    statement = serializers.CharField(max_length=1000)
    scope = serializers.DictField(required=False, default=dict)


class WaiverCreateSerializer(serializers.Serializer):
    employeeId = serializers.UUIDField()
    key = serializers.CharField(max_length=40)
    reason = serializers.CharField(min_length=3, max_length=300)
    expiresOn = serializers.DateField(required=True, allow_null=False)


class WaiverRevokeSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=3, max_length=300, required=False, allow_blank=False)


class WaiverSerializer(serializers.ModelSerializer):
    employeeId = serializers.UUIDField(source='employee_id', read_only=True)
    expiresOn = serializers.DateField(source='expires_on', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = AttendanceRequirementWaiver
        fields = ['id', 'employeeId', 'key', 'reason', 'expiresOn', 'createdAt']
        read_only_fields = fields


class BlockedAttemptSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    employeeCode = serializers.CharField(source='employee.employee_id', read_only=True)
    fullName = serializers.CharField(source='employee.full_name', read_only=True)
    attemptedAt = serializers.DateTimeField(source='attempted_at', read_only=True)
    punchType = serializers.CharField(source='punch_type', read_only=True)
    source = serializers.CharField(read_only=True)
    missing = serializers.ListField(source='missing_keys', child=serializers.CharField(), read_only=True)
