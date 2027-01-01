"""
The skills a position needs, and what they say about the person who holds it.

A required skill the person has on neither list is a gap. A required skill they have only as a secondary skill is one to strengthen,
and a helpful skill they do not have is a next step, followed by what goes well with the skills they have. Different ways of writing a
skill count as the same one (services_role_skills.skill_key).

While nobody has written the skills on the position, the person is compared with what is usual for their job title (role_skill_catalogue).
`source` says which of the two it was, because "usual" is only a starting point.
"""
from __future__ import annotations

from datetime import date
from itertools import islice

from django.db import transaction

from apps.accounts.models import AuditLog, Position, PositionSkill, User
from apps.accounts.services_position_change_rules import held_placement
from apps.accounts.services_role_skills import related_skills, role_skills, skill_key
from core.optional_tables import WAITING_FOR_DATABASE, has_table

MAX_POSITION_SKILLS = 30
MAX_NEXT_STEPS = 6          # suggestions in all, unless the position's own list has more helpful skills
MAX_USUAL_HELPFUL = 4       # of them from the job title, so there is room for what goes well with the person's own skills

SOURCE_POSITION = 'position'
SOURCE_JOB_TITLE = 'job_title'


def readiness() -> dict:
    is_ready = has_table(PositionSkill)
    return {'is_ready': is_ready, 'waiting_message': '' if is_ready else WAITING_FOR_DATABASE}


def needed_skills(position: Position) -> list[dict]:
    if not has_table(PositionSkill):
        return []
    rows = PositionSkill.objects.filter(position=position)
    return [{'skill_name': row.skill_name, 'importance': row.importance, 'responsibility': row.responsibility} for row in rows]


def replace_needed_skills(position: Position, skills: list[dict], actor: User, ip_address: str | None) -> list[dict]:
    """Makes the position's skills exactly this list (already checked by the serializer). Recorded when something changed."""
    with transaction.atomic():
        Position.objects.select_for_update().filter(pk=position.pk).first()
        before = needed_skills(position)
        if before == skills:
            return before
        PositionSkill.objects.filter(position=position).delete()
        PositionSkill.objects.bulk_create(
            PositionSkill(position=position, order=order, updated_by=actor, **skill) for order, skill in enumerate(skills)
        )
        AuditLog.objects.create(
            user=actor, action='position_skills_updated', module='org_structure', object_id=str(position.pk), ip_address=ip_address,
            branch=actor.branch or '',
            changes={'position': position.title, 'before': [row['skill_name'] for row in before], 'after': [row['skill_name'] for row in skills]},
        )
    return skills


def _needed_for(employee: User) -> tuple[str, str, list[dict]]:
    """(source, job title, skills to compare with). No source for somebody without a position and without a job title."""
    placement = held_placement(employee, date.today())
    title = placement.position.title if placement else employee.designation
    if placement and (written := needed_skills(placement.position)):
        return SOURCE_POSITION, title, written
    if not title.strip():
        return '', '', []
    return SOURCE_JOB_TITLE, title, role_skills(title, placement.position.org_unit.name if placement else employee.department)


def _to_develop(name: str, *, responsibility: str = '', alternatives: list[str] | None = None, builds_on: str = '') -> dict:
    return {'skill_name': name, 'responsibility': responsibility, 'alternatives': alternatives or [], 'builds_on': builds_on}


def _next_steps(helpful: list[dict], source: str, mentioned: list[str], held: list[str]) -> list[dict]:
    """Helpful skills not held yet, then what goes well with the skills held."""
    steps = helpful[:MAX_USUAL_HELPFUL] if source == SOURCE_JOB_TITLE else list(helpful)
    known = {skill_key(name) for name in mentioned}
    related = ((name, builds_on) for name, builds_on in related_skills(held) if skill_key(name) not in known)
    for name, builds_on in islice(related, max(0, MAX_NEXT_STEPS - len(steps))):
        steps.append(_to_develop(name, builds_on=builds_on))
    return steps


def skill_needs(employee: User, primary: list[str], secondary: list[str]) -> dict:
    """The employee's skills compared with those of the position they hold today."""
    source, title, needed = _needed_for(employee)
    main, further = ({skill_key(name) for name in names} for names in (primary, secondary))
    gaps, strengthen, helpful, mentioned = [], [], [], []
    for skill in needed:
        names = [skill['skill_name'], *skill.get('alternatives', [])]
        mentioned += names
        is_required = skill['importance'] == PositionSkill.REQUIRED
        held = next((name for name in names if skill_key(name) in main | further), None)
        if held is None:
            entry = _to_develop(names[0], responsibility=skill['responsibility'], alternatives=names[1:])
            (gaps if is_required else helpful).append(entry)
        elif is_required and source == SOURCE_POSITION and skill_key(held) not in main:
            strengthen.append(_to_develop(held, responsibility=skill['responsibility']))
    required_count = sum(skill['importance'] == PositionSkill.REQUIRED for skill in needed)
    return {
        **readiness(), 'source': source, 'position': title,
        'required_count': required_count, 'met_count': required_count - len(gaps),
        'gaps': gaps, 'strengthen': strengthen, 'next_steps': _next_steps(helpful, source, mentioned, [*primary, *secondary]),
    }
