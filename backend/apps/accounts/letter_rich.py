"""Turns a letter's rich text (the small allow-list of tags from email_blocks_safe) into paragraphs and list items for the PDF drawer."""
from html import escape
from html.parser import HTMLParser

from apps.accounts.email_blocks_safe import clean_rich_text, safe_link, style_values

SIMPLE_TAGS = {'b': 'b', 'strong': 'b', 'i': 'i', 'em': 'i', 'u': 'u', 's': 'strike', 'strike': 'strike', 'sub': 'sub', 'sup': 'super'}
HEADING_POINTS = {'h1': 20, 'h2': 16, 'h3': 14}
BLOCKS = ('p', 'div', 'blockquote', 'h1', 'h2', 'h3')


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self.buffer: list[str] = []
        self.lists: list[dict] = []          # open lists: {"ordered": bool, "count": int}
        self.in_item = False
        self.spans: list[str] = []           # what each open <span> must close with, innermost last
        self.block: dict = {'align': None, 'heading': None}   # the open paragraph's alignment and heading size

    def _flush(self, kind: str = 'p', number: int | None = None) -> None:
        markup = ''.join(self.buffer).strip()
        self.buffer = []
        if markup:
            heading = self.block['heading']
            if heading:
                markup = f'<font size="{heading}"><b>{markup}</b></font>'
            self.items.append({'kind': kind, 'markup': markup, 'number': number, 'align': self.block['align']})

    def _open_span(self, style: str) -> None:
        found = style_values(style)
        opening, closing = [], []
        if 'color' in found or 'background-color' in found or 'font-size' in found:
            attrs = ''.join([f' color="{found["color"]}"' if 'color' in found else '',
                             f' backColor="{found["background-color"]}"' if 'background-color' in found else '',
                             f' size="{found["font-size"]}"' if 'font-size' in found else ''])
            opening.append(f'<font{attrs}>'); closing.insert(0, '</font>')
        for key, tag in (('font-weight', 'b'), ('font-style', 'i'), ('underline', 'u'), ('line-through', 'strike')):
            if found.get(key):
                opening.append(f'<{tag}>'); closing.insert(0, f'</{tag}>')
        self.buffer.append(''.join(opening))
        self.spans.append(''.join(closing))

    def handle_starttag(self, tag, attrs):
        if tag == 'span':
            self._open_span(dict(attrs).get('style') or '')
        elif tag in BLOCKS:
            self._flush()
            self.block = {'align': style_values(dict(attrs).get('style') or '').get('text-align'), 'heading': HEADING_POINTS.get(tag)}
        elif tag in SIMPLE_TAGS:
            self.buffer.append(f'<{SIMPLE_TAGS[tag]}>')
        elif tag == 'br':
            self.buffer.append('<br/>')
        elif tag == 'a':
            href = safe_link(dict(attrs).get('href') or '')
            self.buffer.append(f'<a href="{escape(href, quote=True)}" color="#1a56db">')
        elif tag in ('ul', 'ol'):
            self._flush()
            self.lists.append({'ordered': tag == 'ol', 'count': 0})
        elif tag == 'li':
            self._flush()
            self.in_item = True
            if self.lists:
                self.lists[-1]['count'] += 1

    def handle_endtag(self, tag):
        if tag == 'span' and self.spans:
            self.buffer.append(self.spans.pop())
        elif tag in BLOCKS:
            self._flush()
            self.block = {'align': None, 'heading': None}
        elif tag in SIMPLE_TAGS:
            self.buffer.append(f'</{SIMPLE_TAGS[tag]}>')
        elif tag == 'a':
            self.buffer.append('</a>')
        elif tag == 'li':
            current = self.lists[-1] if self.lists else {'ordered': False, 'count': 0}
            self._flush('li', current['count'] if current['ordered'] else None)
            self.in_item = False
        elif tag in ('ul', 'ol') and self.lists:
            self._flush()
            self.lists.pop()

    def handle_data(self, data):
        self.buffer.append(escape(data, quote=False))


def rich_to_paragraphs(html: str) -> list[dict]:
    """[{"kind": "p"|"li", "markup": "<b>..</b>", "number": int|None}] — markup is the reportlab paragraph subset."""
    parser = _Paragraphs()
    parser.feed(clean_rich_text(html))
    parser.close()
    parser._flush()
    return parser.items
