"""What the email builder lets through: colours, numbers, links and the small set of HTML tags allowed inside a text block.

A design is typed by people and stored as data, then turned into mail HTML. Nothing from it reaches the mail unchecked: colours must
be #rrggbb, numbers are clamped, links must be http(s)/mailto/tel, and rich text keeps only a short list of tags and attributes.
"""
import re
from html import escape
from html.parser import HTMLParser

HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
PLACEHOLDER = re.compile(r'^\{[a-zA-Z_][a-zA-Z0-9_]*\}$')
SAFE_SCHEMES = ('https://', 'http://', 'mailto:', 'tel:')
ALLOWED_TAGS = {'p', 'br', 'b', 'strong', 'i', 'em', 'u', 'a', 'ul', 'ol', 'li', 'span'}
VOID_TAGS = {'br'}


def colour(value, fallback: str) -> str:
    text = str(value or '').strip()
    return text.lower() if HEX.match(text) else fallback


def number(value, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return fallback


def choice(value, allowed, fallback: str) -> str:
    return value if value in allowed else fallback


def is_allowed_link(value: str) -> bool:
    """Valid while the design is being saved: a safe-scheme link, or one placeholder such as {onboarding_link}."""
    text = (value or '').strip()
    return bool(text) and (text.lower().startswith(SAFE_SCHEMES) or bool(PLACEHOLDER.match(text)))


def safe_link(value: str) -> str:
    """Checked again after placeholders are filled in, so a variable can never turn into javascript: or data:."""
    text = (value or '').strip()
    return text if text.lower().startswith(SAFE_SCHEMES) else '#'


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open_tags: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            return
        extra = ''
        if tag == 'a':
            href = dict(attrs).get('href') or ''
            extra = f' href="{escape(href if (is_allowed_link(href)) else "#", quote=True)}" style="color:inherit;text-decoration:underline;"'
        self.out.append(f'<{tag}{extra}>')
        if tag not in VOID_TAGS:
            self.open_tags.append(tag)

    def handle_endtag(self, tag):
        if tag in ALLOWED_TAGS and tag not in VOID_TAGS and tag in self.open_tags:
            while self.open_tags:
                last = self.open_tags.pop()
                self.out.append(f'</{last}>')
                if last == tag:
                    break

    def handle_data(self, data):
        self.out.append(escape(data, quote=False))


def clean_rich_text(html: str, max_length: int = 20000) -> str:
    """Keep only the allowed tags (links limited to safe schemes), escape everything else, and close any tag left open."""
    cleaner = _Cleaner()
    cleaner.feed((html or '')[:max_length])
    cleaner.close()
    while cleaner.open_tags:
        cleaner.out.append(f'</{cleaner.open_tags.pop()}>')
    return ''.join(cleaner.out)
