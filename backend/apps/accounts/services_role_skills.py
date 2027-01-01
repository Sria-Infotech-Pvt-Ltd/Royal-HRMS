"""
The built-in skill catalogue (role_skill_catalogue) applied to one person: the skills usual in their role, what goes well with the skills
they have, and the names a skill box offers. Works on names only; nothing is read from the database or sent anywhere.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from apps.accounts.role_skill_catalogue import (
    GENERAL_FAMILY,
    LEADING_HELPFUL,
    LEADING_USUAL,
    LEADING_WORDS,
    RELATED_SKILLS,
    ROLE_FAMILIES,
    SENIOR_HELPFUL,
    SENIOR_WORDS,
    SKILL_ALIASES,
    RoleFamily,
)


def _plain(name: str) -> str:
    """Without spaces and punctuation, so "Node JS" is "node.js"; + and # stay, so C, C++ and C# are three skills."""
    return re.sub(r"[\s._/\\,;:&()'\"*!?|-]", '', str(name).casefold())


_ALIAS_KEYS = {alias: _plain(name) for alias, name in SKILL_ALIASES.items()}


def skill_key(name: str) -> str:
    """What makes two names the same skill when they are compared: "ReactJS" is "React", "MS Excel" is "Microsoft Excel"."""
    plain = _plain(name)
    return _ALIAS_KEYS.get(plain, plain) or str(name).casefold().strip()


_RELATED = {skill_key(name): (name, related) for name, related in RELATED_SKILLS.items()}


def _words_of(text: str) -> str:
    return f" {' '.join(re.sub(r'[^a-z0-9&/.+#-]', ' ', text.casefold()).split())} "


def _has_word(text: str, words: Iterable[str]) -> bool:
    return any(f' {word}' in text for word in words)


def role_family(*texts: str) -> RoleFamily:
    """The family of the first text that names one (job title, then org unit). Broad families come last."""
    prepared = [_words_of(text) for text in texts if text]
    for is_broad in (False, True):
        for text in prepared:
            for family in ROLE_FAMILIES:
                if family.is_broad == is_broad and _has_word(text, family.words):
                    return family
    return GENERAL_FAMILY


def _entry(names: str, importance: str) -> dict:
    first, *others = names.split('|')
    return {'skill_name': first, 'importance': importance, 'responsibility': '', 'alternatives': others}


def role_skills(title: str, *others: str) -> list[dict]:
    """The skills usual in this role (`required`) and the ones that help (`helpful`), in the shape of a position's own list."""
    family = role_family(title, *others)
    own_title = _words_of(title)
    is_leading = _has_word(own_title, LEADING_WORDS)
    usual = family.usual + (LEADING_USUAL if is_leading else ())
    helpful = (LEADING_HELPFUL if is_leading else SENIOR_HELPFUL if _has_word(own_title, SENIOR_WORDS) else ()) + family.helpful
    entries, seen = [], set()
    for names, importance in [*((name, 'required') for name in usual), *((name, 'helpful') for name in helpful)]:
        entry = _entry(names, importance)
        keys = {skill_key(name) for name in (entry['skill_name'], *entry['alternatives'])}
        if not keys & seen:
            entries.append(entry)
        seen |= keys
    return entries


def related_skills(held: Iterable[str]) -> list[tuple[str, str]]:
    """(skill, the held skill it goes well with), none of them held already. One round per held skill, so no single one fills the list."""
    names = list(held)
    seen = {skill_key(name) for name in names}
    queues = [(name, list(_RELATED[skill_key(name)][1])) for name in names if skill_key(name) in _RELATED]
    found = []
    while any(queue for _, queue in queues):
        for name, queue in queues:
            while queue:
                candidate = queue.pop(0)
                if skill_key(candidate) not in seen:
                    seen.add(skill_key(candidate))
                    found.append((candidate, name))
                    break
    return found


def role_names(title: str, held: Iterable[str]) -> list[str]:
    """What to offer first in a skill box: the role's own skills, then what goes well with the skills held."""
    entries = role_skills(title) if title.strip() else []
    names = [name for entry in entries for name in (entry['skill_name'], *entry['alternatives'])]
    return names + [name for name, _ in related_skills(held)]


def _all_names() -> tuple[str, ...]:
    families = [*ROLE_FAMILIES, GENERAL_FAMILY]
    groups = [names for family in families for names in (*family.usual, *family.helpful)]
    groups += [*LEADING_USUAL, *LEADING_HELPFUL, *RELATED_SKILLS, *(name for related in RELATED_SKILLS.values() for name in related)]
    by_key = {}
    for group in groups:
        for name in group.split('|'):
            by_key.setdefault(skill_key(name), name)
    return tuple(sorted(by_key.values(), key=str.casefold))


CATALOGUE_NAMES = _all_names()
