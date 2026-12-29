"""Request validation for the Smart Geo Attendance API. Every serializer lists its fields explicitly."""
from rest_framework import serializers

_B64 = r'^[A-Za-z0-9+/_=-]+$'


class StrictSerializer(serializers.Serializer):
    """Rejects unknown fields instead of silently ignoring them."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({name: 'Unexpected field.' for name in sorted(unknown)})
        return super().to_internal_value(data)


class NoBodySerializer(StrictSerializer):
    """For endpoints that take no input: any field sent is refused."""


class CodeRequestSerializer(StrictSerializer):
    reason = serializers.CharField(min_length=3, max_length=300, trim_whitespace=True, error_messages={
        'required': 'Please tell HR why you need a new phone code.', 'blank': 'Please tell HR why you need a new phone code.',
        'min_length': 'Please write at least 3 characters.', 'max_length': 'Please keep the reason within 300 characters.'})


class EmployeeChallengeSerializer(StrictSerializer):
    purpose = serializers.ChoiceField(choices=['enroll', 'reauthorize', 'activate'])
    fingerprint = serializers.RegexField(r'^[0-9a-f]{64}$', required=False, allow_blank=True, default='')


class DeviceMetadataSerializer(StrictSerializer):
    manufacturer = serializers.CharField(max_length=64)
    model = serializers.CharField(max_length=64)
    androidVersion = serializers.CharField(max_length=64)
    appVersion = serializers.CharField(max_length=64)


class EnrollSerializer(StrictSerializer):
    challengeId = serializers.RegexField(r'^[0-9a-f]{32}$')
    publicKey = serializers.RegexField(_B64, max_length=256)
    signature = serializers.RegexField(_B64, max_length=160)
    metadata = DeviceMetadataSerializer()
    enrollmentCode = serializers.CharField(max_length=16, required=False, allow_blank=True, default='')
    # Android key attestation chain, leaf first, each certificate base64 DER. Optional: what a missing or failing chain does is the attestation_mode rule.
    attestation = serializers.ListField(child=serializers.RegexField(_B64, max_length=12000), max_length=6, required=False, default=list)


class ReauthorizeSerializer(StrictSerializer):
    challengeId = serializers.RegexField(r'^[0-9a-f]{32}$')
    fingerprint = serializers.RegexField(r'^[0-9a-f]{64}$')
    signature = serializers.RegexField(_B64, max_length=160)


class NativeChallengeSerializer(StrictSerializer):
    fingerprint = serializers.RegexField(r'^[0-9a-f]{64}$')


class TokenRequestSerializer(StrictSerializer):
    challengeId = serializers.RegexField(r'^[0-9a-f]{32}$')
    fingerprint = serializers.RegexField(r'^[0-9a-f]{64}$')
    signature = serializers.RegexField(_B64, max_length=160)


class ReasonSerializer(StrictSerializer):
    reason = serializers.CharField(min_length=3, max_length=300)


class OpenEnrollmentSerializer(StrictSerializer):
    reason = serializers.CharField(min_length=3, max_length=300, required=False, default='')
    windowHours = serializers.IntegerField(min_value=1, required=False)  # the longest allowed is a rule, checked in the service
    sendEmail = serializers.BooleanField(required=False, default=False)  # also email the code to the employee


class ActivateSerializer(StrictSerializer):
    """Daily activation. The working date and verification time are NOT accepted: the server derives both."""

    challengeId = serializers.RegexField(r'^[0-9a-f]{32}$')
    fingerprint = serializers.RegexField(r'^[0-9a-f]{64}$')
    signature = serializers.RegexField(_B64, max_length=160)
    latitude = serializers.FloatField(required=False, allow_null=True, default=None)
    longitude = serializers.FloatField(required=False, allow_null=True, default=None)
    accuracy = serializers.FloatField(required=False, allow_null=True, default=None)
    face_embedding = serializers.ListField(child=serializers.FloatField(), max_length=2048, required=False, allow_null=True, default=None)
    liveness_passed = serializers.BooleanField(required=False, allow_null=True, default=None)
    liveness_score = serializers.FloatField(required=False, allow_null=True, default=None)
    capture_session_id = serializers.CharField(required=False, allow_blank=True, default='', max_length=64)

    def validate_face_embedding(self, value):
        if value is None:
            return value
        from apps.attendance.services_face_descriptor import validate_descriptor

        return validate_descriptor(value)


class RecoverySerializer(StrictSerializer):
    workingDate = serializers.DateField()
    kind = serializers.ChoiceField(choices=['ADD_EVENT', 'CORRECT_TIME', 'EXCLUDE_EVENT'])
    payload = serializers.DictField()
    reason = serializers.CharField(min_length=3, max_length=300)


class DecisionSerializer(StrictSerializer):
    approve = serializers.BooleanField()
    remarks = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')
    basisRevision = serializers.RegexField(r'^[0-9a-f]{32}$', required=False)


class AdminSettingsSerializer(StrictSerializer):
    isEnabled = serializers.BooleanField(required=False)
    arrival_reminder_lead_minutes = serializers.IntegerField(min_value=0, max_value=120, required=False)
    shift_start_reminder_enabled = serializers.BooleanField(required=False)
    repeat_interval_minutes = serializers.IntegerField(min_value=1, max_value=60, required=False)
    max_repeat_count = serializers.IntegerField(min_value=0, max_value=10, required=False)
    escalation_after_minutes = serializers.IntegerField(min_value=1, max_value=240, required=False)
    follow_up_interval_minutes = serializers.IntegerField(min_value=5, max_value=240, required=False)
    daily_reminder_limit = serializers.IntegerField(min_value=1, max_value=30, required=False)
    snooze_minutes = serializers.IntegerField(min_value=1, max_value=30, required=False)
    allow_sound = serializers.BooleanField(required=False)
    allow_vibration = serializers.BooleanField(required=False)


class EligibilitySerializer(StrictSerializer):
    isEnabled = serializers.BooleanField()
    branchId = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=3, max_length=300)


class BulkEligibilitySerializer(StrictSerializer):
    isEnabled = serializers.BooleanField()
    employeeIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)
    reason = serializers.CharField(min_length=3, max_length=300)
    sendCodes = serializers.BooleanField(required=False, default=False)  # also email each newly switched-on person a phone code

    def validate(self, attrs):
        if attrs.get('sendCodes') and not attrs['isEnabled']:
            raise serializers.ValidationError({'sendCodes': 'Phone codes can only be sent when switching people on.'})
        return attrs


class ReverseSerializer(StrictSerializer):
    reason = serializers.CharField(min_length=3, max_length=300)


class DirectCorrectionSerializer(StrictSerializer):
    workingDate = serializers.DateField()
    kind = serializers.ChoiceField(choices=['ADD_EVENT', 'CORRECT_TIME', 'EXCLUDE_EVENT', 'ACKNOWLEDGE'])
    payload = serializers.DictField(required=False, default=dict)
    reason = serializers.CharField(min_length=3, max_length=300)
    basisRevision = serializers.RegexField(r'^[0-9a-f]{32}$')


class LiveSettingsSerializer(StrictSerializer):
    liveEnabled = serializers.BooleanField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)
    faceCoversAuto = serializers.BooleanField(required=False)
    faceCoversAutoReason = serializers.CharField(required=False, min_length=3, max_length=300)


class PushTokenSerializer(StrictSerializer):
    token = serializers.CharField(min_length=20, max_length=4096)


class ConsentSerializer(StrictSerializer):
    textVersion = serializers.CharField(max_length=20)


class RulesUpdateSerializer(StrictSerializer):
    # name -> new value, or null to go back to the default. Names and ranges are checked against the catalogue in services/rules.py.
    rules = serializers.DictField(child=serializers.JSONField(allow_null=True), allow_empty=False)


class LiveModeSerializer(StrictSerializer):
    mode = serializers.ChoiceField(choices=['live', 'shadow'])
    reason = serializers.CharField(min_length=3, max_length=300)
