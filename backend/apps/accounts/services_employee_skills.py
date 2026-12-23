"""Primary and secondary skills of an employee (Employment & Assignment → Skills & Expertise).

Stored as EmployeeSkill rows (models_family_skills): `is_primary` True is a primary skill, False a secondary one. The same rows
back My Profile's self-service list (views_skills, where a person may attach a certificate), so a skill an employee added
there shows as secondary, and HR moving it between the lists keeps its certificate.

Rules for every write (HR edit, Hire, self-service): whitespace trimmed and collapsed, never empty, at most
MAX_SKILL_LENGTH characters, no duplicate ignoring case (within a list, or across the two lists), at most MAX_SKILLS in all.
A name that matches the skill master (SkillMaster, by name ignoring case) is linked to it.
"""
from __future__ import annotations

import logging

from django.db import transaction

from apps.accounts.models import AuditLog, EmployeeSkill, SkillMaster, User

logger = logging.getLogger(__name__)

MAX_SKILL_LENGTH = 150     # EmployeeSkill.skill_text; the self-service form uses the same limit
MAX_SKILLS = 50            # serializers_skills.MAX_SKILLS_PER_EMPLOYEE
SUGGESTION_LIMIT = 15


class SkillValidationError(Exception):
    def __init__(self, message: str, field: str = 'primary_skills'):
        super().__init__(message)
        self.message = message
        self.field = field


def normalize_skill(raw) -> str:
    return ' '.join(str(raw if raw is not None else '').split())


def _clean_list(raw, field: str, label: str) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise SkillValidationError(f'{label} must be a list.', field)
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            raise SkillValidationError(f'Each {label.lower()[:-1]} must be text.', field)
        name = normalize_skill(item)
        if not name:
            raise SkillValidationError('A skill cannot be empty.', field)
        if len(name) > MAX_SKILL_LENGTH:
            raise SkillValidationError(f'Keep each skill under {MAX_SKILL_LENGTH} characters.', field)
        key = name.casefold()
        if key in seen:
            raise SkillValidationError(f'"{name}" is listed twice.', field)
        seen.add(key)
        cleaned.append(name)
    return cleaned


def clean_skill_lists(primary, secondary) -> tuple[list[str], list[str]]:
    """Validated, trimmed lists, or SkillValidationError naming the field to fix."""
    primary_names = _clean_list(primary, 'primary_skills', 'Primary skills')
    secondary_names = _clean_list(secondary, 'secondary_skills', 'Secondary skills')
    primary_keys = {name.casefold() for name in primary_names}
    for name in secondary_names:
        if name.casefold() in primary_keys:
            raise SkillValidationError(f'"{name}" cannot be both a primary and a secondary skill.', 'secondary_skills')
    if len(primary_names) + len(secondary_names) > MAX_SKILLS:
        raise SkillValidationError(f'An employee can have up to {MAX_SKILLS} skills in all.', 'secondary_skills')
    return primary_names, secondary_names


def _row_name(row: EmployeeSkill) -> str:
    return row.skill.name if row.skill_id and row.skill else row.skill_text


def skill_lists(employee: User) -> dict:
    rows = EmployeeSkill.objects.filter(employee=employee).select_related('skill').order_by('created_at', 'id')
    primary, secondary = [], []
    for row in rows:
        (primary if row.is_primary else secondary).append(_row_name(row))
    return {'primary_skills': primary, 'secondary_skills': secondary}


def _master_for(name: str) -> SkillMaster | None:
    return SkillMaster.objects.filter(name__iexact=name, is_active=True).first()


def replace_skills(employee: User, primary, secondary, actor: User | None, ip_address=None) -> dict:
    """Makes the employee's skills exactly these two lists. Returns the saved lists. Audited when anything changed."""
    primary_names, secondary_names = clean_skill_lists(primary, secondary)
    wanted = {name.casefold(): (name, True) for name in primary_names}
    wanted.update({name.casefold(): (name, False) for name in secondary_names})
    certificates_to_delete = []
    with transaction.atomic():
        User.objects.select_for_update().filter(pk=employee.pk).first()   # one edit of this person's skills at a time
        before = skill_lists(employee)
        kept: set[str] = set()
        for row in EmployeeSkill.objects.filter(employee=employee).select_related('skill'):
            key = _row_name(row).casefold()
            if key not in wanted or key in kept:
                if row.certificate:
                    certificates_to_delete.append(row.certificate)
                row.delete()
                continue
            kept.add(key)
            name, is_primary = wanted[key]
            changed = []
            if row.is_primary != is_primary:
                row.is_primary = is_primary
                changed.append('is_primary')
            if not row.skill_id and row.skill_text != name:
                row.skill_text = name
                changed.append('skill_text')
            if changed:
                row.save(update_fields=changed + ['updated_at'])
        for key, (name, is_primary) in wanted.items():
            if key not in kept:
                EmployeeSkill.objects.create(employee=employee, skill_text=name, skill=_master_for(name), is_primary=is_primary)
        after = skill_lists(employee)
        changes = {
            field: {'from': before[field], 'to': after[field]}
            for field in ('primary_skills', 'secondary_skills') if before[field] != after[field]
        }
        if changes:
            AuditLog.objects.create(
                user=actor, action='employee_skills_updated', module='employees', object_id=str(employee.pk),
                changes=changes, branch=employee.branch or '', ip_address=ip_address,
            )
        transaction.on_commit(lambda: _delete_certificates(certificates_to_delete))
    return after


def _delete_certificates(files) -> None:
    for certificate in files:
        try:
            certificate.delete(save=False)
        except Exception:
            logger.warning('Could not delete a removed skill certificate file', exc_info=True)


def suggestions(query: str, is_including_used: bool = True) -> list[str]:
    """Skill names to offer while typing: the skill master first, then (unless is_including_used is False) names already used
    on employee records, which are other people's free text and so only for those who manage records."""
    term = normalize_skill(query)[:MAX_SKILL_LENGTH]
    masters = SkillMaster.objects.filter(is_active=True)
    used = EmployeeSkill.objects.exclude(skill_text='') if is_including_used else EmployeeSkill.objects.none()
    if term:
        masters = masters.filter(name__icontains=term)
        used = used.filter(skill_text__icontains=term)
    names: list[str] = []
    seen: set[str] = set()
    for name in list(masters.order_by('name').values_list('name', flat=True)[:SUGGESTION_LIMIT]) + list(
        used.order_by('skill_text').values_list('skill_text', flat=True).distinct()[:SUGGESTION_LIMIT * 2]
    ):
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            names.append(name)
        if len(names) >= SUGGESTION_LIMIT:
            break
    return names

