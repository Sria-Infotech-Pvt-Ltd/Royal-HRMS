"""The payslip's look: fonts, colours and one builder per section of the page (reportlab Platypus flowables).

A white A4 portrait page: a compact header (logo and company details on the left, PAYSLIP with the month on the right) over a thin
brand-coloured rule, then the employee details, attendance, the earnings and deductions side by side, the net salary, year to date and
employer contributions. Flowables let a long payslip run onto a second page without clipping; the earnings/deductions heading repeats there.

Fonts: Inter 4.1 Regular and SemiBold (SIL Open Font License 1.1; pdf_fonts/OFL.txt), embedded as subsets so the rupee sign renders and
the text stays selectable in every viewer. The company has no brand-colour setting today, so the palette below is the fallback the
payslip design specifies.
"""
from functools import cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Image, KeepTogether, Paragraph, Spacer, Table, TableStyle

from apps.payroll.services_payslip_pdf_format import RUPEE_SIGN, format_inr

PRIMARY = colors.HexColor('#172B49')
SECONDARY = colors.HexColor('#334155')
SECTION_BG = colors.HexColor('#F1F5F9')
BORDER = colors.HexColor('#E2E8F0')
TEXT = colors.HexColor('#0F172A')
MUTED = colors.HexColor('#64748B')

FONT_DIR = Path(__file__).resolve().parent / 'pdf_fonts'
REGULAR, SEMIBOLD = 'PayslipInter', 'PayslipInter-SemiBold'
CONTENT_WIDTH = 178 * mm   # A4 (210 mm) less 16 mm margins
LOGO_MAX_WIDTH, LOGO_MAX_HEIGHT = 38 * mm, 18 * mm
RADIUS = [2.5, 2.5, 2.5, 2.5]


@cache
def register_fonts() -> None:
    pdfmetrics.registerFont(TTFont(REGULAR, str(FONT_DIR / 'Inter-Regular.ttf')))
    pdfmetrics.registerFont(TTFont(SEMIBOLD, str(FONT_DIR / 'Inter-SemiBold.ttf')))
    pdfmetrics.registerFontFamily(REGULAR, normal=REGULAR, bold=SEMIBOLD, italic=REGULAR, boldItalic=SEMIBOLD)


def _style(name, font=REGULAR, size=8.4, color=TEXT, leading=None, **extra) -> ParagraphStyle:
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading or size * 1.32, textColor=color, **extra)


STYLES = {
    'company': _style('company', SEMIBOLD, 12.5, TEXT, 15.5),
    'company_meta': _style('company_meta', size=7.3, color=MUTED, leading=9.6),
    'title': _style('title', SEMIBOLD, 15, PRIMARY, 18, alignment=TA_RIGHT),
    'title_month': _style('title_month', SEMIBOLD, 9.5, TEXT, 12.5, alignment=TA_RIGHT),
    'title_meta': _style('title_meta', size=7.5, color=SECONDARY, leading=10, alignment=TA_RIGHT),
    'section': _style('section', SEMIBOLD, 7.8, PRIMARY, 10, spaceBefore=9, spaceAfter=4),
    'section_note': _style('section_note', size=7, color=MUTED, leading=9, spaceAfter=4),
    'label': _style('label', size=6.8, color=MUTED, leading=8.8),
    'value': _style('value', SEMIBOLD, 8.4, TEXT, 10.8),
    'cell': _style('cell', size=8.2, color=TEXT, leading=10.6),
    'cell_muted': _style('cell_muted', size=8.2, color=MUTED, leading=10.6),
    'amount': _style('amount', size=8.2, color=TEXT, leading=10.6, alignment=TA_RIGHT),
    'head': _style('head', SEMIBOLD, 7.2, SECONDARY, 9.4),
    'head_amount': _style('head_amount', SEMIBOLD, 7.2, SECONDARY, 9.4, alignment=TA_RIGHT),
    'total': _style('total', SEMIBOLD, 8.4, TEXT, 10.8),
    'total_amount': _style('total_amount', SEMIBOLD, 8.4, TEXT, 10.8, alignment=TA_RIGHT),
    'net_label': _style('net_label', size=8.2, color=SECONDARY, leading=11),
    'net_figure': _style('net_figure', SEMIBOLD, 8.6, TEXT, 11, alignment=TA_RIGHT),
    'net_amount': _style('net_amount', SEMIBOLD, 17, PRIMARY, 20.5, alignment=TA_RIGHT),
    'net_amount_label': _style('net_amount_label', SEMIBOLD, 7.4, SECONDARY, 9.6, alignment=TA_RIGHT),
    'words': _style('words', size=7.6, color=SECONDARY, leading=10),
}


def _p(text: str, style: str) -> Paragraph:
    """A paragraph of plain text: escaped, so a component or company name containing & or < prints as written."""
    return Paragraph(escape(str(text)), STYLES[style])


def _table_style(commands: list) -> TableStyle:
    """Every table names the embedded font: otherwise reportlab draws its plain-text (empty) cells in Helvetica, which is not embedded."""
    return TableStyle([('FONTNAME', (0, 0), (-1, -1), REGULAR), *commands])


def section_heading(title: str, note: str = '') -> list:
    return [_p(title.upper(), 'section'), *([_p(note, 'section_note')] if note else [])]


# ─── Header ──────────────────────────────────────────────────────────────────

def _logo_flowable(logo) -> Image | None:
    """The logo scaled to fit 38 x 18 mm with its proportions kept (a transparent background stays transparent)."""
    if not logo:
        return None
    data, reader = logo
    width, height = reader.getSize()
    scale = min(LOGO_MAX_WIDTH / width, LOGO_MAX_HEIGHT / height)
    return Image(BytesIO(data), width=width * scale, height=height * scale, mask='auto', hAlign='LEFT')


def header(company: dict, document) -> list:
    """`company` is company_header_details()'s result. No logo, or one that cannot be read: the company name stands alone."""
    details = [_p(company['name'], 'company')] if company['name'] else []
    details += [_p(line, 'company_meta') for line in company['lines']]
    logo = _logo_flowable(company['logo'])
    right_width = 52 * mm
    left_width = CONTENT_WIDTH - right_width
    if logo is not None:
        left = Table([[logo, details]], colWidths=[logo.drawWidth + 5 * mm, left_width - logo.drawWidth - 5 * mm])
        left.setStyle(_table_style([('VALIGN', (0, 0), (-1, -1), 'TOP'), *_no_padding()]))
    else:
        left = details
    right = [_p('PAYSLIP', 'title'), _p(document.month_label, 'title_month')]
    if document.pay_date:
        right.append(_p(f'Payment date: {document.pay_date}', 'title_meta'))
    table = Table([[left, right]], colWidths=[left_width, right_width])
    table.setStyle(_table_style([('VALIGN', (0, 0), (-1, -1), 'TOP'), *_no_padding()]))
    return [table, HRFlowable(width='100%', thickness=1.2, color=PRIMARY, spaceBefore=7, spaceAfter=2)]


def _no_padding() -> list:
    return [(side, (0, 0), (-1, -1), 0) for side in ('LEFTPADDING', 'RIGHTPADDING', 'TOPPADDING', 'BOTTOMPADDING')]


# ─── Label/value grids (employee details, attendance, year to date) ──────────

def detail_grid(pairs: list, columns: int = 4, shaded: bool = False, width: float = CONTENT_WIDTH) -> Table:
    """(label, value) pairs laid out `columns` to a row, label small and grey above the value; long values wrap in their cell."""
    cells = [[_p(label, 'label'), _p(value, 'value')] for label, value in pairs]
    cells += [''] * (-len(cells) % columns)
    rows = [cells[i:i + columns] for i in range(0, len(cells), columns)]
    table = Table(rows, colWidths=[width / columns] * columns, cornerRadii=RADIUS)
    style = [
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5.5),
    ]
    if shaded:
        style.append(('BACKGROUND', (0, 0), (-1, -1), SECTION_BG))
    else:
        style += [('BOX', (0, 0), (-1, -1), 0.6, BORDER), ('LINEBELOW', (0, 0), (-1, -2), 0.5, BORDER)]
    table.setStyle(_table_style(style))
    return table


# ─── Earnings and deductions ─────────────────────────────────────────────────

def _line_cells(lines: list, index: int) -> list:
    if index < len(lines):
        return [_p(lines[index].label, 'cell'), _p(format_inr(lines[index].amount, with_symbol=False), 'amount')]
    return ['', '']


def earnings_and_deductions(document) -> Table:
    """Two aligned tables in one grid (earnings left, deductions right), so rows line up however many lines each side has. The
    heading row repeats when the table continues on the next page."""
    deductions = document.deductions
    rows = [[_p('Earnings', 'head'), _p(f'Amount ({RUPEE_SIGN})', 'head_amount'), '',
             _p('Deductions', 'head'), _p(f'Amount ({RUPEE_SIGN})', 'head_amount')]]
    for index in range(max(len(document.earnings), len(deductions), 1)):
        right = _line_cells(deductions, index)
        if not deductions and index == 0:
            right = [_p('No deductions this period', 'cell_muted'), '']
        rows.append([*_line_cells(document.earnings, index), '', *right])
    rows.append([
        _p('Gross earnings', 'total'), _p(format_inr(document.gross_earnings), 'total_amount'), '',
        _p('Total deductions', 'total'), _p(format_inr(document.total_deductions), 'total_amount'),
    ])
    half = (CONTENT_WIDTH - 6 * mm) / 2
    table = Table(rows, colWidths=[half - 31 * mm, 31 * mm, 6 * mm, half - 31 * mm, 31 * mm], repeatRows=1)
    style = [
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('TOPPADDING', (0, 0), (-1, -1), 4.2), ('BOTTOMPADDING', (0, 0), (-1, -1), 4.6),
        ('LEFTPADDING', (2, 0), (2, -1), 0), ('RIGHTPADDING', (2, 0), (2, -1), 0),
    ]
    for first, last in ((0, 1), (3, 4)):
        style += [
            ('BACKGROUND', (first, 0), (last, 0), SECTION_BG),
            ('LINEBELOW', (first, 0), (last, -2), 0.5, BORDER),
            ('BACKGROUND', (first, -1), (last, -1), SECTION_BG),
            ('LINEABOVE', (first, -1), (last, -1), 0.9, PRIMARY),
        ]
    table.setStyle(_table_style(style))
    return table


# ─── Net salary ──────────────────────────────────────────────────────────────

def _net_breakdown(document, width: float) -> Table:
    """Gross earnings, any additions paid outside gross, and total deductions: the stored figures that lead to net pay."""
    rows = [[_p('Gross earnings', 'net_label'), _p(format_inr(document.gross_earnings), 'net_figure')]]
    if document.adjustments_outside_gross:
        rows.append([_p('Add: adjustments and arrears', 'net_label'), _p(format_inr(document.adjustments_outside_gross), 'net_figure')])
    rows.append([_p('Less: total deductions', 'net_label'), _p(format_inr(document.total_deductions), 'net_figure')])
    table = Table(rows, colWidths=[width - 34 * mm, 34 * mm])
    table.setStyle(_table_style([*_no_padding(), ('BOTTOMPADDING', (0, 0), (-1, -2), 3), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    return table


def net_salary(document) -> KeepTogether:
    """The net salary band: how the stored net pay is reached on the left, net pay itself on the right, the amount in words below."""
    padding = 9
    breakdown_width = 92 * mm
    net = [_p('NET SALARY PAYABLE', 'net_amount_label'), _p(format_inr(document.net_pay), 'net_amount')]
    rows = [
        [_net_breakdown(document, breakdown_width - 2 * padding), net],
        [_p(f'Amount in words: {document.net_pay_in_words}', 'words'), ''],
    ]
    table = Table(rows, colWidths=[breakdown_width, CONTENT_WIDTH - breakdown_width])
    table.setStyle(_table_style([
        ('BACKGROUND', (0, 0), (-1, -1), SECTION_BG),
        ('LINEBEFORE', (0, 0), (0, -1), 3, PRIMARY),
        ('SPAN', (0, 1), (-1, 1)),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), padding), ('RIGHTPADDING', (0, 0), (-1, -1), padding),
        ('TOPPADDING', (0, 0), (-1, 0), 8), ('BOTTOMPADDING', (0, 0), (-1, 0), 7),
        ('TOPPADDING', (0, 1), (-1, 1), 6), ('BOTTOMPADDING', (0, 1), (-1, 1), 8),
        ('LINEBELOW', (0, 0), (-1, 0), 0.5, BORDER),
    ]))
    return KeepTogether([Spacer(1, 9), table])


# ─── Year to date and employer contributions ─────────────────────────────────

def employer_contributions(document, width: float) -> Table:
    rows = [[_p(line.label, 'cell'), _p(format_inr(line.amount, with_symbol=False), 'amount')] for line in document.employer_lines]
    rows.append([_p('Total employer contributions', 'total'), _p(format_inr(document.employer_total), 'total_amount')])
    table = Table(rows, colWidths=[width - 32 * mm, 32 * mm], cornerRadii=RADIUS)
    table.setStyle(_table_style([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4.4),
        ('BOX', (0, 0), (-1, -1), 0.6, BORDER),
        ('LINEBELOW', (0, 0), (-1, -3), 0.5, BORDER),
        ('LINEABOVE', (0, -1), (-1, -1), 0.9, PRIMARY),
        ('BACKGROUND', (0, -1), (-1, -1), SECTION_BG),
    ]))
    return table


def ytd_and_employer(document) -> KeepTogether:
    """Year to date (left) and employer contributions (right), side by side to keep a typical payslip on one page. Either is left
    out when there is nothing on record for it."""
    gap = 6 * mm
    has_both = document.ytd is not None and bool(document.employer_lines)
    width = (CONTENT_WIDTH - gap) / 2 if has_both else CONTENT_WIDTH
    columns = []
    if document.ytd is not None:
        ytd = document.ytd
        pairs = [('Gross earnings', format_inr(ytd.gross)), ('Total deductions', format_inr(ytd.deductions)),
                 ('Income tax (TDS)', format_inr(ytd.income_tax)), ('Net pay', format_inr(ytd.net))]
        periods = f'{ytd.periods} pay period{"" if ytd.periods == 1 else "s"}'
        grid = detail_grid(pairs, columns=2 if has_both else 4, width=width)
        columns.append(section_heading('Year to date', f'{ytd.period_label} · {periods}') + [grid])
    if document.employer_lines:
        employer = section_heading('Employer contributions', 'In addition to salary; not part of take-home pay.')
        employer.append(employer_contributions(document, width))
        if document.has_gratuity:
            employer += [Spacer(1, 3), _p('Gratuity is an accrual at the current gratuity rate, not a payment.', 'section_note')]
        columns.append(employer)
    if not columns:
        return KeepTogether([])
    cells, widths = ([columns[0], '', columns[1]], [width, gap, width]) if has_both else ([columns[0]], [width])
    table = Table([cells], colWidths=widths)
    table.setStyle(_table_style([('VALIGN', (0, 0), (-1, -1), 'TOP'), *_no_padding()]))
    return KeepTogether([Spacer(1, 6), table])
