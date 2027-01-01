"""The rules for grades and job templates that the position and job template serializers share."""
from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import JobTemplate
from apps.accounts.services_job_grades import GRADES, is_grade

UNKNOWN_GRADE = f"Choose a grade from the list: {', '.join(GRADES)}."
FIXED_BY_TEMPLATE = 'The grade comes from the job template. Choose another job template, or none, to change it.'
RETIRED_TEMPLATE = 'This job template is no longer in use. Choose another one.'
FIXED_TEMPLATE_GRADE = 'The grade of a job template cannot be changed.'


class PositionGradeMixin:
    """A position has a grade of the structure, and with a job template exactly that template's grade. A grade or a template from
    before the structure stays until somebody chooses a new one."""

    def validate_grade(self, value: str) -> str:
        stored = self.instance.grade if self.instance else ''
        grade = value.strip().upper()
        if grade == stored.strip().upper():
            return stored
        if grade and not is_grade(grade):
            raise serializers.ValidationError(UNKNOWN_GRADE)
        return grade

    def validate_job_template(self, template: JobTemplate | None) -> JobTemplate | None:
        if template is not None and self._is_new(template) and not (template.is_active and is_grade(template.band)):
            raise serializers.ValidationError(RETIRED_TEMPLATE)
        return template

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        template = attrs.get('job_template', self.instance.job_template if self.instance else None)
        if template is None or not is_grade(template.band):
            return attrs
        if self._is_new(template):
            attrs['grade'] = template.band
        elif attrs.get('grade', template.band) != template.band:
            raise serializers.ValidationError({'grade': FIXED_BY_TEMPLATE})
        return attrs

    def _is_new(self, template: JobTemplate) -> bool:
        return self.instance is None or self.instance.job_template_id != template.pk


class JobTemplateSerializer(serializers.ModelSerializer):
    band = serializers.CharField(max_length=20)

    class Meta:
        model = JobTemplate
        fields = ('id', 'name', 'band', 'is_active')
        read_only_fields = ('id',)

    def validate_band(self, value: str) -> str:
        grade = value.strip().upper()
        if self.instance is not None:
            if grade != self.instance.band.strip().upper():
                raise serializers.ValidationError(FIXED_TEMPLATE_GRADE)
            return self.instance.band
        if not is_grade(grade):
            raise serializers.ValidationError(UNKNOWN_GRADE)
        return grade
