"""My Profile → Skills & Certificates: an employee lists their skills one by one, each with an optional certificate."""
from django.db.models import Q
from django.urls import reverse
from rest_framework import serializers

from apps.accounts.models import EmployeeSkill
from apps.accounts.serializers import validate_document_upload

MAX_SKILLS_PER_EMPLOYEE = 50


class EmployeeSkillSerializer(serializers.ModelSerializer):
    """One skill as the profile shows it. certificate_url is the backend proxy (the stored file itself is private)."""
    skill_name      = serializers.SerializerMethodField()
    certificate_url = serializers.SerializerMethodField()

    class Meta:
        model  = EmployeeSkill
        fields = ['id', 'skill_name', 'is_primary', 'certificate_name', 'certificate_size', 'certificate_url', 'created_at']

    def get_skill_name(self, obj):
        return obj.skill.name if obj.skill_id else obj.skill_text

    def get_certificate_url(self, obj):
        request = self.context.get('request')
        if not obj.certificate or not request:
            return None
        return request.build_absolute_uri(reverse('my-skill-certificate', args=[obj.pk]))


class EmployeeSkillCreateSerializer(serializers.Serializer):
    """Adding one skill: its name, and a certificate if the employee has one (same file rules as employee documents)."""
    skill_name  = serializers.CharField(
        max_length=150, trim_whitespace=True,
        error_messages={'blank': 'Enter the skill name.', 'required': 'Enter the skill name.'},
    )
    certificate = serializers.FileField(required=False, allow_null=True)

    def validate_skill_name(self, value):
        employee = self.context['employee']
        existing = EmployeeSkill.objects.filter(employee=employee)
        if existing.filter(Q(skill_text__iexact=value) | Q(skill__name__iexact=value)).exists():
            raise serializers.ValidationError('This skill is already on your profile.')
        if existing.count() >= MAX_SKILLS_PER_EMPLOYEE:
            raise serializers.ValidationError(f'You can list up to {MAX_SKILLS_PER_EMPLOYEE} skills.')
        return value

    def validate_certificate(self, value):
        if not value:
            return None
        return validate_document_upload(value)
