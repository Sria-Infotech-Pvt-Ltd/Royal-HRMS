"""Checks the list of skills a position needs."""
from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import PositionSkill
from apps.accounts.services_employee_skills import MAX_SKILL_LENGTH, normalize_skill
from apps.accounts.services_position_skills import MAX_POSITION_SKILLS


class PositionSkillSerializer(serializers.Serializer):
    skill_name = serializers.CharField(max_length=MAX_SKILL_LENGTH)
    importance = serializers.ChoiceField(choices=PositionSkill.IMPORTANCE_CHOICES)
    responsibility = serializers.CharField(max_length=200, allow_blank=True, default='')

    def validate_skill_name(self, value: str) -> str:
        return normalize_skill(value)

    def validate_responsibility(self, value: str) -> str:
        return normalize_skill(value)


class PositionSkillListSerializer(serializers.Serializer):
    skills = PositionSkillSerializer(many=True, max_length=MAX_POSITION_SKILLS)

    def validate_skills(self, skills: list[dict]) -> list[dict]:
        seen: set[str] = set()
        for skill in skills:
            key = skill['skill_name'].casefold()
            if key in seen:
                raise serializers.ValidationError(f'"{skill["skill_name"]}" is listed twice.')
            seen.add(key)
        return [dict(skill) for skill in skills]
