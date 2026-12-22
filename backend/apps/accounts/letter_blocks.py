"""What a letter design may contain, and the checks applied before it is saved or drawn.

A design is data typed by people: {"blocks": [{"id", "type", "props"}]}. Every block is reduced here to a known type with clamped
numbers, allowed choices and bounded text, so the PDF drawer never receives anything it does not expect.
"""
from apps.accounts.email_blocks_safe import choice, clean_rich_text, colour, number

BLOCK_TYPES = ('meta', 'heading', 'paragraph', 'section', 'details', 'table', 'salary_table', 'signature', 'acceptance',
               'divider', 'spacer', 'page_break')
MAX_BLOCKS = 120
MAX_ROWS = 40
MAX_COLUMNS = 5
MAX_TEXT = 2000
ALIGNS = ('left', 'center', 'right', 'justify')
HEADING_SIZES = ('sm', 'md', 'lg', 'xl')
HEADING_STYLES = ('plain', 'display', 'script')   # display: large spaced capitals in the accent colour; script: the flowing name line of a certificate


class LetterError(ValueError):
    """The design is not acceptable; the message names the block and why, and is safe to show to HR."""


def _text(value, limit: int = MAX_TEXT) -> str:
    return str(value or '')[:limit]


def _rows(value, columns: int) -> list[list[str]]:
    if not isinstance(value, list):
        return []
    rows = []
    for row in value[:MAX_ROWS]:
        cells = row if isinstance(row, list) else []
        rows.append([_text(cell, 300) for cell in (cells + [''] * columns)[:columns]])
    return rows


def _pairs(value) -> list[dict]:
    if not isinstance(value, list):
        return []
    return [{'label': _text(item.get('label'), 100), 'value': _text(item.get('value'), 300)}
            for item in value[:MAX_ROWS] if isinstance(item, dict)]


def _normalise_props(kind: str, props: dict) -> dict:
    align = choice(props.get('align'), ALIGNS, 'left')
    if kind == 'meta':
        return {'left': _text(props.get('left'), 200), 'right': _text(props.get('right'), 200)}
    if kind == 'heading':
        return {'text': _text(props.get('text'), 300), 'size': choice(props.get('size'), HEADING_SIZES, 'md'),
                'align': choice(props.get('align'), ALIGNS, 'center'), 'underline': bool(props.get('underline', True)),
                'style': choice(props.get('style'), HEADING_STYLES, 'plain')}
    if kind == 'paragraph':
        return {'html': clean_rich_text(_text(props.get('html'), 20000)), 'align': choice(props.get('align'), ALIGNS, 'justify')}
    if kind == 'section':
        return {'title': _text(props.get('title'), 200), 'html': clean_rich_text(_text(props.get('html'), 20000)),
                'align': choice(props.get('align'), ALIGNS, 'justify')}
    if kind == 'details':
        return {'rows': _pairs(props.get('rows')), 'label_width': number(props.get('label_width'), 20, 60, 35)}
    if kind == 'table':
        columns = number(props.get('columns'), 1, MAX_COLUMNS, 2)
        return {'columns': columns, 'has_header': bool(props.get('has_header', True)), 'rows': _rows(props.get('rows'), columns)}
    if kind == 'salary_table':
        return {'title': _text(props.get('title'), 100)}
    if kind == 'signature':
        return {'lines': [_text(line, 150) for line in (props.get('lines') or [])[:6]], 'align': align,
                'space_mm': number(props.get('space_mm'), 6, 40, 18)}
    if kind == 'acceptance':
        return {'html': clean_rich_text(_text(props.get('html'), 4000)), 'show_name': bool(props.get('show_name', True)),
                'show_date': bool(props.get('show_date', True)), 'show_signature': bool(props.get('show_signature', True))}
    if kind == 'divider':
        return {'color': colour(props.get('color'), '#9ca3af'), 'thickness': number(props.get('thickness'), 1, 4, 1)}
    if kind == 'spacer':
        return {'height_mm': number(props.get('height_mm'), 2, 80, 8)}
    return {}


def normalise_data(data) -> dict:
    """The design with every block checked; raises LetterError naming the first problem."""
    if not isinstance(data, dict) or not isinstance(data.get('blocks'), list):
        raise LetterError('The design is missing its blocks.')
    if len(data['blocks']) > MAX_BLOCKS:
        raise LetterError(f'A letter can have at most {MAX_BLOCKS} blocks.')
    blocks, seen = [], set()
    for index, block in enumerate(data['blocks'], start=1):
        if not isinstance(block, dict) or block.get('type') not in BLOCK_TYPES:
            raise LetterError(f'Block {index} is not a known kind of block.')
        block_id = str(block.get('id') or f'b{index}')[:40]
        if block_id in seen:
            raise LetterError(f'Block {index} repeats the id "{block_id}".')
        seen.add(block_id)
        props = block.get('props') if isinstance(block.get('props'), dict) else {}
        blocks.append({'id': block_id, 'type': block['type'], 'props': _normalise_props(block['type'], props)})
    return {'blocks': blocks}


def normalise_footer_columns(value) -> list[dict]:
    """Up to 6 footer columns (a certificate lists its values here), each a short title and up to 4 short lines."""
    columns = []
    for item in (value if isinstance(value, list) else [])[:6]:
        if isinstance(item, dict):
            columns.append({'title': _text(item.get('title'), 60), 'lines': [_text(line, 80) for line in (item.get('lines') or [])[:4]]})
    return columns
