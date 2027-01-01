"""Draws a letter design as a PDF with reportlab: the page frame (banner, footer) plus the body blocks, filled with the person's values."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate, Frame, HRFlowable, KeepTogether, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle,
)

from apps.accounts.letter_certificate import PAGE as CERTIFICATE_PAGE, CertificateFrame, SignatureRule, heading_flowable
from apps.accounts.letter_page import PageFrame, read_image
from apps.accounts.letter_rich import rich_to_paragraphs
from apps.accounts.letter_text import fill_rich, fill_text, is_unanswered

ALIGN = {'left': TA_LEFT, 'center': TA_CENTER, 'right': TA_RIGHT, 'justify': TA_JUSTIFY}
HEADING_POINTS = {'sm': 11, 'md': 13, 'lg': 15, 'xl': 18}
GRID = colors.HexColor('#6b7280')


class _Styles:
    def __init__(self, regular: str, bold: str, size: int):
        leading = size * 1.35
        self.body = {name: ParagraphStyle(f'body_{name}', fontName=regular, fontSize=size, leading=leading, alignment=value, spaceAfter=5)
                     for name, value in ALIGN.items()}
        self.cell = ParagraphStyle('cell', fontName=regular, fontSize=size - 1, leading=(size - 1) * 1.3)
        self.cell_bold = ParagraphStyle('cell_bold', parent=self.cell, fontName=bold)
        self.section = ParagraphStyle('section', fontName=bold, fontSize=size, leading=leading, spaceBefore=8, spaceAfter=3)
        self.regular, self.bold, self.size = regular, bold, size

    def heading(self, points: int, align: str) -> ParagraphStyle:
        return ParagraphStyle('heading', fontName=self.bold, fontSize=points, leading=points * 1.3, alignment=ALIGN[align],
                              spaceBefore=4, spaceAfter=8)


def _rich_flowables(html: str, align: str, styles: _Styles, context: dict) -> list:
    flowables = []
    for item in rich_to_paragraphs(fill_rich(html, context)):
        if item['kind'] == 'li':
            bullet = f"{item['number']}." if item['number'] else '\u2022'
            style = ParagraphStyle('li', parent=styles.body[align], leftIndent=16, bulletIndent=4, spaceAfter=2)
            flowables.append(Paragraph(item['markup'], style, bulletText=bullet))
        else:
            flowables.append(Paragraph(item['markup'], styles.body[item.get('align') or align]))
    return flowables


def _grid_table(rows: list[list], widths: list[float], header: bool) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    commands = [('GRID', (0, 0), (-1, -1), 0.5, GRID), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]
    if header:
        commands.append(('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eef0f7')))
    table.setStyle(TableStyle(commands))
    return table


def _cell(text: str, styles: _Styles, context: dict, is_bold: bool = False) -> Paragraph:
    return Paragraph(fill_text(text, context), styles.cell_bold if is_bold else styles.cell)


def _details(props: dict, styles: _Styles, context: dict, width: float) -> list:
    rows = [[_cell(row['label'], styles, context, True), _cell(row['value'], styles, context)]
            for row in props['rows'] if not is_unanswered(row['value'], context)]
    if not rows:
        return []
    first = width * props['label_width'] / 100
    return [_grid_table(rows, [first, width - first], False), Spacer(1, 4 * mm)]


def _table(props: dict, styles: _Styles, context: dict, width: float) -> list:
    if not props['rows']:
        return []
    rows = [[_cell(text, styles, context, props['has_header'] and r == 0) for text in row] for r, row in enumerate(props['rows'])]
    return [_grid_table(rows, [width / props['columns']] * props['columns'], props['has_header']), Spacer(1, 4 * mm)]


def _salary_table(props: dict, styles: _Styles, context: dict, width: float) -> list:
    rows = context.get('salary_rows') or []
    if not rows:
        return [Paragraph(fill_text('Compensation details will be shared separately.', context), styles.body['left'])]
    data = [[_cell('EARNINGS', styles, context, True), _cell('MONTHLY', styles, context, True), _cell('ANNUALLY', styles, context, True)]]
    data += [[_cell(label, styles, context, label.lower().startswith('total')), _cell(monthly, styles, context), _cell(annual, styles, context)]
             for label, monthly, annual in rows]
    out = [Paragraph(f'<b>{fill_text(props["title"], context)}</b>', styles.body['center'])] if props['title'] else []
    return out + [_grid_table(data, [width * 0.4, width * 0.3, width * 0.3], True), Spacer(1, 4 * mm)]


def _signature(props: dict, styles: _Styles, context: dict) -> list:
    lines = [Paragraph(fill_text(line, context), styles.body[props['align']]) for line in props['lines'] if line]
    return [KeepTogether([Spacer(1, 6 * mm), *lines[:1], Spacer(1, props['space_mm'] * mm), *lines[1:]])]


def _certificate_signature(props: dict, styles: _Styles, context: dict) -> list:
    """Space to sign, the signing line, then the signatory's name in bold and their title under it."""
    lines = [line for line in props['lines'] if line]
    style = styles.body[props['align']]
    parts = [Paragraph(f'<b>{fill_text(lines[0], context)}</b>', style)] if lines else []
    parts += [Paragraph(fill_text(line, context), style) for line in lines[1:]]
    return [KeepTogether([Spacer(1, props['space_mm'] * mm), SignatureRule(props['align']), *parts])]


def _acceptance(props: dict, styles: _Styles, context: dict, width: float) -> list:
    fields = [label for label, on in (('Name', props['show_name']), ('Date', props['show_date']), ('Signature', props['show_signature'])) if on]
    rows = [[Paragraph(f'{label}: ____________________________', styles.cell)] for label in fields]
    parts = [*_rich_flowables(props['html'], 'justify', styles, context), Spacer(1, 4 * mm)]
    if rows:
        table = Table(rows, colWidths=[width])
        table.setStyle(TableStyle([('TOPPADDING', (0, 0), (-1, -1), 8)]))
        parts.append(table)
    return [KeepTogether(parts)]


def _block_flowables(block: dict, styles: _Styles, context: dict, width: float, certificate: CertificateFrame | None = None) -> list:
    kind, props = block['type'], block['props']
    if kind == 'meta':
        row = [[Paragraph(fill_text(props['left'], context), styles.body['left']), Paragraph(fill_text(props['right'], context), styles.body['right'])]]
        table = Table(row, colWidths=[width * 0.6, width * 0.4])
        table.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
        return [table]
    if kind == 'heading' and props.get('style') in ('display', 'script') and certificate is not None:
        return [heading_flowable(props, context, certificate.style, certificate.accent)]
    if kind == 'heading':
        text = fill_text(props['text'], context)
        return [Paragraph(f'<u>{text}</u>' if props['underline'] else text, styles.heading(HEADING_POINTS[props['size']], props['align']))]
    if kind == 'paragraph':
        return _rich_flowables(props['html'], props['align'], styles, context)
    if kind == 'section':
        return [Paragraph(fill_text(props['title'], context), styles.section), *_rich_flowables(props['html'], props['align'], styles, context)]
    if kind == 'details':
        return _details(props, styles, context, width)
    if kind == 'table':
        return _table(props, styles, context, width)
    if kind == 'salary_table':
        return _salary_table(props, styles, context, width)
    if kind == 'acceptance':
        return _acceptance(props, styles, context, width)
    if kind == 'signature' and certificate is not None:
        return _certificate_signature(props, styles, context)
    if kind == 'signature':
        return _signature(props, styles, context)
    if kind == 'divider':
        return [HRFlowable(width='100%', thickness=props['thickness'], color=colors.HexColor(props['color']), spaceBefore=4, spaceAfter=6)]
    if kind == 'spacer':
        return [Spacer(1, props['height_mm'] * mm)]
    return [PageBreak()] if kind == 'page_break' else []


def render_letter_pdf(data: dict, design, context: dict, title: str = 'Letter') -> bytes:
    """The PDF bytes of a normalised design (letter_blocks.normalise_data) for one person's context."""
    if design is not None and design.layout == 'certificate':
        return _render_certificate(data, design, context, title)
    page = PageFrame(design, context)
    styles = _Styles(page.regular, page.bold, design.font_size if design else 11)
    width, height = A4
    body_width = width - 2 * page.side
    buffer = BytesIO()
    doc = BaseDocTemplate(buffer, pagesize=A4, title=title, author=str(context.get('company_name', '')))
    bottom = page.bottom_margin()
    doc.addPageTemplates([
        PageTemplate(id='first', frames=[Frame(page.side, bottom, body_width, height - bottom - page.top_margin(True), id='f1')],
                     onPage=page.draw, autoNextPageTemplate='later'),
        PageTemplate(id='later', frames=[Frame(page.side, bottom, body_width, height - bottom - page.top_margin(False), id='f2')],
                     onPage=page.draw),
    ])
    story = []
    for block in data['blocks']:
        story.extend(_block_flowables(block, styles, context, body_width))
    doc.build(story or [Spacer(1, 1)])
    return buffer.getvalue()


def _render_certificate(data: dict, design, context: dict, title: str) -> bytes:
    """One landscape page: the drawn frame, seal and values row, with the blocks centred inside it."""
    frame = CertificateFrame(design, context, read_image(design.banner_image), read_image(getattr(design, 'background_image', None)))
    styles = _Styles('Times-Roman', 'Times-Bold', max(design.font_size, 12))
    width, height = CERTIFICATE_PAGE
    body_width = width - 2 * frame.side
    buffer = BytesIO()
    doc = BaseDocTemplate(buffer, pagesize=CERTIFICATE_PAGE, title=title, author=str(context.get('company_name', '')))
    doc.addPageTemplates([PageTemplate(id='certificate', frames=[Frame(frame.side, frame.bottom, body_width, height - frame.bottom - frame.top, id='c1')], onPage=frame.draw)])
    story = []
    for block in ([] if frame.is_name_only else data['blocks']):   # artwork-and-name designs print nothing else
        story.extend(_block_flowables(block, styles, context, body_width, frame))
    doc.build(story or [Spacer(1, 1)])
    return buffer.getvalue()
