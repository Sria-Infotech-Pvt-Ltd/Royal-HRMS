"""
Names offered in a skill box (Primary Skills, Secondary Skills, My Profile, the skills a position needs), best guess first:

  1. usual in the given role, then what goes well with the skills already chosen (services_role_skills)
  2. the skill master
  3. names already used on employee records: other people's free text, so only for those who manage records
  4. the rest of the built-in catalogue

A name of the catalogue is shown the way the skill master writes it, so choosing it links to the company's own entry.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from itertools import chain

from apps.accounts.models import EmployeeSkill, SkillMaster
from apps.accounts.services_employee_skills import MAX_SKILL_LENGTH, MAX_SKILLS, normalize_skill
from apps.accounts.services_role_skills import CATALOGUE_NAMES, role_names, skill_key

SUGGESTION_LIMIT = 15
MAX_MASTER_NAMES = 2000


def _is_match(name: str, term: str) -> bool:
    """The start of the name or of a word in it: "py" finds Python, not Copywriting."""
    lowered = name.casefold()
    return lowered.startswith(term) or any(word.startswith(term) for word in re.split(r'[\s/.()-]+', lowered))


def _master_names(term: str) -> list[str]:
    rows = SkillMaster.objects.filter(is_active=True).order_by('name')
    return list((rows.filter(name__icontains=term) if term else rows).values_list('name', flat=True)[:MAX_MASTER_NAMES])


def _used_names(term: str) -> list[str]:
    rows = EmployeeSkill.objects.exclude(skill_text='')
    rows = rows.filter(skill_text__icontains=term) if term else rows
    return list(rows.order_by('skill_text').values_list('skill_text', flat=True).distinct()[:SUGGESTION_LIMIT * 2])


def suggestions(query: str, *, is_including_used: bool = True, role: str = '', having: Iterable[str] = ()) -> list[str]:
    """Up to SUGGESTION_LIMIT names for what is typed so far, without the ones in `having` (the skills already chosen)."""
    term = normalize_skill(query)[:MAX_SKILL_LENGTH].casefold()
    held = [normalize_skill(name)[:MAX_SKILL_LENGTH] for name in list(having)[:MAX_SKILLS]]
    masters = _master_names(term)
    master_by_key = {skill_key(name): name for name in masters}
    first = role_names(normalize_skill(role)[:MAX_SKILL_LENGTH], held)
    rest = CATALOGUE_NAMES if term else role_names('Other', ())   # nothing typed: a few general skills rather than A to Z
    built_in = [[master_by_key.get(skill_key(name), name) for name in names if _is_match(name, term)] for names in (first, rest)]
    used = _used_names(term) if is_including_used else []

    names: list[str] = []
    seen = {name.casefold() for name in held}
    seen_keys = {skill_key(name) for name in held}
    for name, is_built_in in chain(
        ((name, True) for name in built_in[0]), ((name, False) for name in (*masters, *used)), ((name, True) for name in built_in[1]),
    ):
        # The company's own names are dropped only when they are the same word for word; ours also when it is the same skill.
        if name.casefold() in seen or (is_built_in and skill_key(name) in seen_keys):
            continue
        seen.add(name.casefold())
        seen_keys.add(skill_key(name))
        names.append(name)
        if len(names) == SUGGESTION_LIMIT:
            break
    return names
