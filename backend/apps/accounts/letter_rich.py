"""Turns a letter's rich text (the small allow-list of tags from email_blocks_safe) into paragraphs and list items for the PDF drawer."""
from html import escape
from html.parser import HTMLParser

from apps.accounts.email_blocks_safe import clean_rich_text, safe_link

SIMPLE_TAGS = {'b': 'b', 'strong': 'b', 'i': 'i', 'em': 'i', 'u': 'u'}


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self.buffer: list[str] = []
        self.lists: list[dict] = []          # open lists: {"ordered": bool, "count": int}
        self.in_item = False

    def _flush(self, kind: str = 'p', number: int | None = None) -> None:
        markup = ''.join(self.buffer).strip()
        self.buffer = []
        if markup:
            self.items.append({'kind': kind, 'markup': markup, 'number': number})

    def handle_starttag(self, tag, attrs):
        if tag in SIMPLE_TAGS:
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
        if tag in SIMPLE_TAGS:
            self.buffer.append(f'</{SIMPLE_TAGS[tag]}>')
        elif tag == 'a':
            self.buffer.append('</a>')
        elif tag == 'p':
            self._flush()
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
