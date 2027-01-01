"""Checks what is sent to the document reading endpoints, and describes consent and readings without any personal value."""
from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import DocumentConsent, DocumentReading
from core.file_validation import validate_file_content

MAX_FILE_SIZE = 5 * 1024 * 1024
CONTENT_TYPES = frozenset({'application/pdf', 'image/jpeg', 'image/png'})


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    document_type = serializers.RegexField(r'^[a-z0-9_]{1,50}$', default='other')
    has_consent = serializers.BooleanField(default=False)

    def validate_file(self, uploaded):
        if uploaded.size > MAX_FILE_SIZE:
            raise serializers.ValidationError('File must be under 5 MB.')
        if uploaded.content_type not in CONTENT_TYPES:
            raise serializers.ValidationError('Only PDF, JPG or PNG files are supported.')
        problem = validate_file_content(uploaded, uploaded.content_type)
        if problem:
            raise serializers.ValidationError(problem)
        return uploaded


class ConsentDecisionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=DocumentConsent.ACTION_CHOICES)


class ApplyReadingSerializer(serializers.Serializer):
    token = serializers.RegexField(r'^[0-9a-f]{32}$')
    fields_to_use = serializers.ListField(child=serializers.CharField(max_length=50), allow_empty=False, max_length=30)


def _name(user) -> str:
    return user.full_name if user else ''


class DocumentConsentSerializer(serializers.ModelSerializer):
    recorded_by = serializers.SerializerMethodField()

    class Meta:
        model = DocumentConsent
        fields = ['id', 'action', 'recorded_by', 'created_at']

    def get_recorded_by(self, consent: DocumentConsent) -> str:
        return _name(consent.recorded_by)


class DocumentReadingSerializer(serializers.ModelSerializer):
    read_by = serializers.SerializerMethodField()
    corrected_by = serializers.SerializerMethodField()

    class Meta:
        model = DocumentReading
        fields = ['field', 'document_type', 'read_by', 'read_at', 'corrected_by', 'corrected_at', 'correction_reason']

    def get_read_by(self, reading: DocumentReading) -> str:
        return _name(reading.read_by)

    def get_corrected_by(self, reading: DocumentReading) -> str:
        return _name(reading.corrected_by)
