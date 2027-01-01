"""Filling {variables} into letter text. Every value is escaped, so a value can never add markup to the PDF."""
import re
from html import escape

VARIABLE = re.compile(r'\{([a-zA-Z_][a-zA-Z0-9_]*)\}')


def _with_periods(text: str, context: dict) -> str:
    """'{probation_months} months' for a one-month probation reads "30 days", as it does everywhere else, not "1 months"."""
    period = context.get('probation_period')
    return text.replace('{probation_months} months', str(period)).replace('{probation_months}</b> months', f'{period}</b>') if period else text


def fill_text(text: str, context: dict) -> str:
    """Escaped text with {name} replaced by its escaped value; an unknown {name} is left as written so HR notices it."""
    def pick(match):
        key = match.group(1)
        return escape(str(context[key]), quote=False) if key in context and context[key] is not None else match.group(0)
    return VARIABLE.sub(pick, escape(_with_periods(text or '', context), quote=False))


def fill_rich(html: str, context: dict) -> str:
    """Rich text with {name} replaced by its escaped value (the html itself was already cleaned when the design was saved)."""
    def pick(match):
        key = match.group(1)
        return escape(str(context[key]), quote=False) if key in context and context[key] is not None else match.group(0)
    return VARIABLE.sub(pick, _with_periods(html or '', context))


def is_unanswered(text: str, context: dict) -> bool:
    """A value made of {variables} that are all empty for this person, such as a band nobody set: its row is left out, not printed blank."""
    return bool(VARIABLE.search(text or '')) and not plain(text, context).strip()


def plain(text: str, context: dict) -> str:
    """Text with variables filled and no escaping, for drawing straight onto the page (footer columns)."""
    return VARIABLE.sub(lambda m: str(context.get(m.group(1), m.group(0)) or ''), _with_periods(text or '', context))
