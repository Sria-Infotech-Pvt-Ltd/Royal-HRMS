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
ALLOWED_TAGS = {'p', 'br', 'b', 'strong', 'i', 'em', 'u', 's', 'strike', 'sub', 'sup', 'a', 'ul', 'ol', 'li', 'span',
                'h1', 'h2', 'h3', 'blockquote', 'div'}
BLOCK_TAGS = {'p', 'h1', 'h2', 'h3', 'blockquote', 'div', 'li'}
FONT_SIZES = {'x-small': 10, 'small': 13, 'medium': 16, 'large': 18, 'x-large': 24, 'xx-large': 32, 'xxx-large': 48}
FONTS = ('Arial', 'Georgia', 'Verdana', 'Tahoma', 'Times New Roman', 'Courier New')
ALIGNS = ('left', 'center', 'right', 'justify')
RGB = re.compile(r'^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*[\d.]+\s*)?\)$')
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


def _hex_of(value: str) -> str:
    """#rrggbb from #rrggbb or rgb(r, g, b); '' for anything else (names, url(), var(), expressions)."""
    text = value.strip().lower()
    if HEX.match(text):
        return text
    match = RGB.match(text)
    if match and all(int(part) <= 255 for part in match.groups()):
        return '#%02x%02x%02x' % tuple(int(part) for part in match.groups())
    return ''


def style_values(style: str) -> dict:
    """The few text styles the editors produce, checked one by one: colour, background, size (px), font, align, bold, italic,
    underline and strike. Anything else, and any value that does not pass, is dropped."""
    found: dict = {}
    for part in (style or '').split(';'):
        name, _, raw = part.partition(':')
        name, value = name.strip().lower(), raw.strip().lower()
        if name in ('color', 'background-color'):
            hex_value = _hex_of(value)
            if hex_value:
                found[name] = hex_value
        elif name == 'font-size':
            size = FONT_SIZES.get(value)
            if size is None and value.endswith('px') and value[:-2].isdigit():
                size = int(value[:-2])
            if size is not None:
                found[name] = max(8, min(60, size))
        elif name == 'font-family':
            family = value.split(',')[0].strip().strip('"\'')
            match = next((font for font in FONTS if font.lower() == family), None)
            if match:
                found[name] = match
        elif name == 'text-align' and value in ALIGNS:
            found[name] = value
        elif name == 'font-weight' and (value == 'bold' or (value.isdigit() and int(value) >= 600)):
            found[name] = 'bold'
        elif name == 'font-style' and value == 'italic':
            found[name] = 'italic'
        elif name == 'text-decoration' or name == 'text-decoration-line':
            if 'underline' in value:
                found['underline'] = True
            if 'line-through' in value:
                found['line-through'] = True
    return found


def clean_style(style: str, is_block: bool) -> str:
    """A style attribute rebuilt from checked values only. Blocks keep just text-align."""
    found = style_values(style)
    out = []
    if 'text-align' in found:
        out.append(f"text-align:{found['text-align']}")
    if not is_block:
        for name in ('color', 'background-color'):
            if name in found:
                out.append(f'{name}:{found[name]}')
        if 'font-size' in found:
            out.append(f"font-size:{found['font-size']}px")
        if 'font-family' in found:
            out.append(f"font-family:'{found['font-family']}'")
        if 'font-weight' in found:
            out.append('font-weight:bold')
        if 'font-style' in found:
            out.append('font-style:italic')
        lines = [word for word, key in (('underline', 'underline'), ('line-through', 'line-through')) if found.get(key)]
        if lines:
            out.append(f"text-decoration:{' '.join(lines)}")
    return ';'.join(out)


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
        elif tag == 'span' or tag in BLOCK_TAGS:
            style = clean_style(dict(attrs).get('style') or '', is_block=tag != 'span')
            extra = f' style="{escape(style, quote=True)}"' if style else ''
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
