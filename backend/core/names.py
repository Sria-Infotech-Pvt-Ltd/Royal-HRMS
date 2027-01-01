"""One standard for how a person's name is stored: Title Case, single spaces.

Used wherever an employee or candidate account is created or renamed (forms, bulk import, hiring), so
"durga prasad", "DURGA PRASAD" and "dURGA pRASAD" all end up as "Durga Prasad".
"""
import re

# Words that stay lower case inside a name (never the first word): "Mohammed bin Salman", "Ludwig van Beethoven".
_PARTICLES = frozenset({'bin', 'bint', 'van', 'von', 'der', 'den', 'de', 'del', 'della', 'di', 'da', 'du', 'la', 'le', 'al', 'el', 'ibn', 'binti'})
_ROMAN_SUFFIXES = frozenset({'ii', 'iii', 'iv', 'vi', 'vii', 'viii'})
_DOT_GLUED = re.compile(r'(?<=[^\W\d_])\.(?=[^\W\d_])')   # "K.Ravi" -> "K. Ravi"
_APOSTROPHES = ("'", '\u2019')


def _capitalise(piece: str) -> str:
    return piece[:1].upper() + piece[1:].lower()


def _apostrophe_word(word: str) -> str:
    """O'brien -> O'Brien, d'souza -> D'Souza (each side of the apostrophe starts with a capital)."""
    for mark in _APOSTROPHES:
        if mark in word:
            return mark.join(_capitalise(part) for part in word.split(mark))
    return _capitalise(word)


def _plain_word(word: str) -> str:
    lowered = word.lower()
    if len(lowered) > 3 and lowered.startswith('mc') and lowered[2].isalpha():
        return 'Mc' + _capitalise(lowered[2:])          # mcdonald -> McDonald
    return _apostrophe_word(word)


def _one_word(word: str, is_first: bool) -> str:
    stripped = word.rstrip('.')
    if len(stripped) == 1 and stripped.isalpha():
        return word.upper()                              # an initial: "k." -> "K."
    if '-' in word:
        return '-'.join(_plain_word(part) for part in word.split('-'))
    if not is_first and stripped.lower() in _PARTICLES:
        return word.lower()
    if not is_first and stripped.lower() in _ROMAN_SUFFIXES:
        return word.upper()                              # "iii" -> "III"
    return _plain_word(word)


def clean_person_name(name: str) -> str:
    """Return the name in the one standard: trimmed, single spaces, each word in Title Case.

    Handles initials (K. Ravi Kumar), apostrophes (O'Brien), hyphens (Anne-Marie), "Mc" names and lower-case
    particles (bin, van, de). Names in scripts without capital letters (Hindi, Telugu ...) pass through unchanged
    apart from the spacing.
    """
    text = _DOT_GLUED.sub('. ', str(name or ''))
    words = text.split()
    return ' '.join(_one_word(word, index == 0) for index, word in enumerate(words))


def clean_full_name(first_name: str, last_name: str, middle_name: str = '') -> str:
    """first + middle + last name joined and cleaned (an empty part leaves no stray space)."""
    return clean_person_name(f'{first_name or ""} {middle_name or ""} {last_name or ""}')


def split_stored_name(full_name: str, middle_name: str = '') -> tuple[str, str, str]:
    """(first, middle, last) of a stored full name. The middle name is kept on its own, so the full name is split around it; when
    it is not part of the full name (people saved before it was included), first is the first word and last is the rest."""
    full, middle = ' '.join((full_name or '').split()), ' '.join((middle_name or '').split())
    first, separator, last = full.lower().partition(f' {middle.lower()} ') if middle else ('', '', '')
    if separator:
        return full[:len(first)], middle, full[len(full) - len(last):]
    first, _, last = full.partition(' ')
    return first, middle, last
