"""
Serializers for Face Registration APIs.

Write serializers validate incoming requests.
Read serializers shape outgoing responses.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from rest_framework import serializers

from core.person_photos import photo_url_of
from apps.attendance.models import FACE_CONSENT_TEXT_VERSION, KNOWN_CONSENT_TEXT_VERSIONS, FaceRegistrationRequest

User = get_user_model()


# ══════════════════════════════════════════════════════════════════════════════
#  Write serializers
# ══════════════════════════════════════════════════════════════════════════════

def _validate_consent_acknowledged(value: bool) -> bool:
    """
    Shared validator for both submit serializers below — must be explicitly
    True, not just "present". A missing/False value means the consent
    checkbox was never actually ticked, so the request must be rejected
    rather than silently defaulting consent to given.
    """
    if not value:
        raise serializers.ValidationError(
            'You must acknowledge the biometric consent notice before submitting a face capture.'
        )
    return value


class _CaptureQualityFieldsMixin(serializers.Serializer):
    """
    Optional multi-frame capture quality metadata (see frontend lib/faceApi/
    multiFrameCapture.ts) — shared by both submit paths below. Both fields
    are optional and independent of face_embedding's own validation: a
    caller that hasn't adopted the multi-frame pipeline yet (or a future
    single-shot path) simply omits them, and the stored registration ends
    up with capture_frame_count/capture_variance = null, same as every
    pre-existing row. Never trusted for anything security-relevant on their
    own — they're audit/reporting metadata about HOW face_embedding was
    produced, not a substitute for validating face_embedding itself.
    """
    capture_frame_count = serializers.IntegerField(required=False, allow_null=True, default=None, min_value=1)
    capture_variance    = serializers.FloatField(required=False, allow_null=True, default=None, min_value=0)
    # Optional new recognition model descriptor (plan Phase 3, services_face_shadow): kept only when it comes from the
    # model the server is configured for, and only if it is a valid unit-length vector.
    shadow_embedding     = serializers.ListField(
        child=serializers.FloatField(), required=False, allow_null=True, default=None, max_length=1024,
    )
    shadow_model_version = serializers.CharField(required=False, allow_blank=True, default='', max_length=50)
    capture_quality_score = serializers.FloatField(required=False, allow_null=True, default=None, min_value=0, max_value=1)

    def validate_capture_quality_score(self, value):
        from django.conf import settings

        minimum = float(getattr(settings, 'FACE_REGISTRATION_MIN_QUALITY', 0.0) or 0.0)
        if minimum > 0 and (value is None or value < minimum):
            raise serializers.ValidationError(
                'The face capture was not clear enough to keep as your Face ID. Please try again in good, even light, '
                'looking straight at the camera and holding still.'
            )
        return value

    def validate_face_embedding(self, value):
        # NaN, infinity, all-zero or absurd values are refused before anything is stored (services_face_descriptor).
        from apps.attendance.services_face_descriptor import validate_descriptor

        return validate_descriptor(value)

    def validate_shadow_embedding(self, value):
        if not value:
            return None
        from apps.attendance.services_face_signals import SignalsError, _clean_embedding

        try:
            return _clean_embedding(value)
        except SignalsError as exc:
            raise serializers.ValidationError(str(exc)) from exc


def registration_extras(data: dict) -> dict:
    """Model fields for FaceRegistrationRequest.objects.create from the optional capture extras above."""
    from apps.attendance.services_face_shadow import configured_version

    extras = {'capture_quality_score': data.get('capture_quality_score')}
    version = configured_version()
    if data.get('shadow_embedding') and version and data.get('shadow_model_version') == version:
        extras.update({'shadow_embedding': data['shadow_embedding'], 'shadow_model_version': version})
    return extras


class FaceRegistrationSubmitSerializer(_CaptureQualityFieldsMixin):
    """
    POST /api/attendance/face-registration/

    Accepts only the already-computed embedding vector and liveness-check
    result the frontend produced — never a raw image. consent_acknowledged
    confirms the employee ticked the consent notice shown before capture
    started (FaceRegistrationModal) — the view stamps the actual
    consent_given_at timestamp server-side from this boolean, never trusting
    a client-supplied timestamp. consent_text_version is the notice version
    the browser displayed, stored as sent once validated.
    """
    face_embedding       = serializers.ListField(child=serializers.FloatField(), allow_empty=False)
    liveness_passed      = serializers.BooleanField()
    liveness_score       = serializers.FloatField(required=False, allow_null=True, default=None)
    consent_acknowledged = serializers.BooleanField(validators=[_validate_consent_acknowledged])
    # The version of the notice the browser actually DISPLAYED (frontend lib/faceApi/consentNotice.ts); only the known
    # versions are accepted. The view refuses v2 while the server face check is on (services_face_notice).
    # Optional for deploy safety: a page loaded before this release sends no version and only ever showed v2.
    consent_text_version = serializers.ChoiceField(choices=KNOWN_CONSENT_TEXT_VERSIONS, required=False,
                                                   default=FACE_CONSENT_TEXT_VERSION)


class FaceRegistrationHRRegisterSerializer(_CaptureQualityFieldsMixin):
    """
    POST /api/attendance/face-registration/register/

    Same capture fields as FaceRegistrationSubmitSerializer, plus which
    employee this capture is for — the view resolves employee_uuid and
    checks it's a real, active user before anything is created.
    consent_acknowledged here confirms HR obtained the employee's consent in
    person before this witnessed capture (HRFaceCaptureModal) — same
    server-side timestamp handling as the self-service path.
    """
    employee_uuid        = serializers.CharField()
    # Optional why-note kept in the audit entry; optional so the existing HR screen keeps working unchanged.
    reason               = serializers.CharField(required=False, allow_blank=True, default='', max_length=300)
    face_embedding       = serializers.ListField(child=serializers.FloatField(), allow_empty=False)
    liveness_passed      = serializers.BooleanField()
    liveness_score       = serializers.FloatField(required=False, allow_null=True, default=None)
    consent_acknowledged = serializers.BooleanField(validators=[_validate_consent_acknowledged])
    # The version of the notice the browser actually DISPLAYED (frontend lib/faceApi/consentNotice.ts); only the known
    # versions are accepted. The view refuses v2 while the server face check is on (services_face_notice).
    # Optional for deploy safety: a page loaded before this release sends no version and only ever showed v2.
    consent_text_version = serializers.ChoiceField(choices=KNOWN_CONSENT_TEXT_VERSIONS, required=False,
                                                   default=FACE_CONSENT_TEXT_VERSION)


class FaceRegistrationDecisionSerializer(serializers.Serializer):
    """PATCH /api/attendance/face-registration/<uuid:pk>/review/"""
    status = serializers.ChoiceField(choices=[
        FaceRegistrationRequest.STATUS_APPROVED,
        FaceRegistrationRequest.STATUS_REJECTED,
    ])
    notes  = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')

    def validate(self, attrs):
        # An employee is told why a rejection happened (in-app and by email); "no reason" is not an answer. Approving
        # needs no remarks.
        attrs['notes'] = (attrs.get('notes') or '').strip()
        if attrs['status'] == FaceRegistrationRequest.STATUS_REJECTED and not attrs['notes']:
            raise serializers.ValidationError({'notes': 'Please give a reason for rejecting this Face ID registration.'})
        return attrs


# ══════════════════════════════════════════════════════════════════════════════
#  Read serializers
# ══════════════════════════════════════════════════════════════════════════════

class FaceRegistrationReadSerializer(serializers.ModelSerializer):
    """
    Excludes face_embedding — an approver decides from liveness_passed/
    liveness_score alone and never needs the raw vector, so it's never
    sent back over the wire.
    """
    employee_name    = serializers.SerializerMethodField()
    employee_email   = serializers.SerializerMethodField()
    employee_code    = serializers.SerializerMethodField()
    branch_name      = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model  = FaceRegistrationRequest
        fields = [
            'id', 'employee_name', 'employee_email', 'employee_code', 'branch_name', 'profile_photo_url',
            'liveness_passed', 'liveness_score', 'embedding_model_version',
            'capture_frame_count', 'capture_variance', 'capture_quality_score',
            'status', 'approved_by_name', 'approved_at', 'notes', 'created_at',
        ]

    def get_employee_name(self, obj: FaceRegistrationRequest) -> str:
        return obj.employee.full_name if obj.employee_id else ''

    def get_profile_photo_url(self, obj: FaceRegistrationRequest):
        return photo_url_of(obj.employee, self.context.get('request')) if obj.employee_id else None

    def get_employee_email(self, obj: FaceRegistrationRequest) -> str:
        return obj.employee.email if obj.employee_id else ''

    def get_employee_code(self, obj: FaceRegistrationRequest) -> str:
        return obj.employee.employee_id if obj.employee_id else ''

    def get_branch_name(self, obj: FaceRegistrationRequest) -> str:
        if obj.branch_id:
            return obj.branch.branch_name
        return (obj.employee.branch or '') if obj.employee_id else ''

    def get_approved_by_name(self, obj: FaceRegistrationRequest) -> str:
        return obj.approved_by.full_name if obj.approved_by_id else ''


class FaceRegistrationEmployeeSerializer(serializers.ModelSerializer):
    """
    Minimal projection for the HR face-registration employee picker —
    deliberately excludes profile/bank/address fields that a general
    employee-list endpoint would carry; this picker only needs enough to
    identify who's sitting in front of the camera.
    """
    uuid = serializers.CharField(source='id')
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model  = User
        fields = ['uuid', 'employee_id', 'full_name', 'email', 'branch', 'department', 'designation', 'profile_photo_url']

    def get_profile_photo_url(self, obj):
        return photo_url_of(obj, self.context.get('request'))


class FaceRosterEmployeeSerializer(FaceRegistrationEmployeeSerializer):
    """The picker row plus that person's Face ID state (approved / pending / rejected / none), read from the list's annotation."""
    face_status = serializers.SerializerMethodField()

    class Meta(FaceRegistrationEmployeeSerializer.Meta):
        fields = FaceRegistrationEmployeeSerializer.Meta.fields + ['face_status']

    def get_face_status(self, obj) -> str:
        return getattr(obj, '_face_state', 'none')
