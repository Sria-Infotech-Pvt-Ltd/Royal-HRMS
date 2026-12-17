"""Filling {variables} into letter text. Every value is escaped, so a value can never add markup to the PDF."""
import re
from html import escape

VARIABLE = re.compile(r'\{([a-zA-Z_][a-zA-Z0-9_]*)\}')


def fill_text(text: str, context: dict) -> str:
    """Escaped text with {name} replaced by its escaped value; an unknown {name} is left as written so HR notices it."""
    def pick(match):
        key = match.group(1)
        return escape(str(context[key]), quote=False) if key in context and context[key] is not None else match.group(0)
    return VARIABLE.sub(pick, escape(text or '', quote=False))


def fill_rich(html: str, context: dict) -> str:
    """Rich text with {name} replaced by its escaped value (the html itself was already cleaned when the design was saved)."""
    def pick(match):
        key = match.group(1)
        return escape(str(context[key]), quote=False) if key in context and context[key] is not None else match.group(0)
    return VARIABLE.sub(pick, html or '')


def plain(text: str, context: dict) -> str:
    """Text with variables filled and no escaping, for drawing straight onto the page (footer columns)."""
    return VARIABLE.sub(lambda m: str(context.get(m.group(1), m.group(0)) or ''), text or '')
