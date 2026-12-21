"""The payslip's design tokens: colours, fonts, sizes and the paragraph styles every section shares.

Fonts: Inter 4.1 Regular and SemiBold (SIL Open Font License 1.1; pdf_fonts/OFL.txt), embedded as subsets so the rupee sign renders and
the text stays selectable in every viewer. The palette is the approved "premium enterprise" one: navy text and banners, soft-blue section
headings, light borders. The brand accent bar under the header takes its colours from the company's own logo (services_pdf_branding).
"""
from functools import cache
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, TableStyle

NAVY = colors.HexColor('#0B2347')
DARK_BLUE = colors.HexColor('#103B68')
ACCENT = colors.HexColor('#008ED6')
HEADING_BG = colors.HexColor('#DCE9F8')
SECTION_BG = colors.HexColor('#F5F8FC')
BORDER = colors.HexColor('#E1E7EF')
TEXT = colors.HexColor('#101828')
SECONDARY = colors.HexColor('#475569')
WHITE = colors.white
# The net-salary banner runs from navy to a mid blue that still carries white text (and prints as a dark band in black and white).
NET_GRADIENT = [NAVY, DARK_BLUE, colors.HexColor('#0B66AD')]
# The accent bar when the logo gives no brand colours (no logo, or a one-colour / greyscale one).
NEUTRAL_ACCENTS = ['#0B2347', '#008ED6']

FONT_DIR = Path(__file__).resolve().parent / 'pdf_fonts'
REGULAR, SEMIBOLD = 'PayslipInter', 'PayslipInter-SemiBold'

PAGE_MARGIN = 10 * mm
CONTENT_WIDTH = 190 * mm          # A4 (210 mm) less 10 mm on each side
RADIUS = 2.2 * mm
SECTION_GAP = 4 * mm
HEADING_HEIGHT = 7.2 * mm
PAD_X = 4 * mm
ICON_SIZE = 3.6 * mm
DASH = '—'                         # a detail that is not on record


@cache
def register_fonts() -> None:
    pdfmetrics.registerFont(TTFont(REGULAR, str(FONT_DIR / 'Inter-Regular.ttf')))
    pdfmetrics.registerFont(TTFont(SEMIBOLD, str(FONT_DIR / 'Inter-SemiBold.ttf')))
    pdfmetrics.registerFontFamily(REGULAR, normal=REGULAR, bold=SEMIBOLD, italic=REGULAR, boldItalic=SEMIBOLD)


def _style(name, font=REGULAR, size=8.2, color=TEXT, leading=None, **extra) -> ParagraphStyle:
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading or size * 1.28, textColor=color, **extra)


STYLES = {
    'company': _style('company', SEMIBOLD, 12.5, NAVY, 15),
    'contact': _style('contact', size=7.5, color=SECONDARY, leading=9.4),
    'label': _style('label', size=6.6, color=SECONDARY, leading=8.4),
    'value': _style('value', SEMIBOLD, 8.2, TEXT, 10.2),
    'cell': _style('cell', size=8.1, color=TEXT, leading=10.2),
    'cell_muted': _style('cell_muted', size=8.1, color=SECONDARY, leading=10.2),
    'amount': _style('amount', size=8.1, color=TEXT, leading=10.2, alignment=TA_RIGHT),
    'row_label': _style('row_label', size=7.9, color=SECONDARY, leading=10),
    'row_value': _style('row_value', SEMIBOLD, 8.1, TEXT, 10, alignment=TA_RIGHT),
    'total': _style('total', SEMIBOLD, 8.4, NAVY, 10.6),
    'total_amount': _style('total_amount', SEMIBOLD, 8.4, NAVY, 10.6, alignment=TA_RIGHT),
    'words': _style('words', SEMIBOLD, 9, WHITE, 11.6),
}


def para(text: str, style: str) -> Paragraph:
    """A paragraph of plain text: escaped, so a component or company name containing & or < prints as written."""
    return Paragraph(escape(str(text)), STYLES[style])


def table_style(commands: list) -> TableStyle:
    """Every table names the embedded font: otherwise reportlab draws its plain-text (empty) cells in Helvetica, which is not embedded."""
    return TableStyle([('FONTNAME', (0, 0), (-1, -1), REGULAR), *commands])


def no_padding() -> list:
    return [(side, (0, 0), (-1, -1), 0) for side in ('LEFTPADDING', 'RIGHTPADDING', 'TOPPADDING', 'BOTTOMPADDING')]


def fit_text(text: str, font: str, size: float, max_width: float) -> str:
    """`text`, cut with an ellipsis if it would be wider than `max_width` (for single-line canvas text such as the page furniture)."""
    if pdfmetrics.stringWidth(text, font, size) <= max_width:
        return text
    while len(text) > 1 and pdfmetrics.stringWidth(text + '…', font, size) > max_width:
        text = text[:-1].rstrip()
    return text + '…'


def fit_size(text: str, font: str, size: float, max_width: float, minimum: float) -> float:
    """The largest font size, from `size` down to `minimum`, at which `text` fits `max_width` on one line."""
    while size > minimum and pdfmetrics.stringWidth(text, font, size) > max_width:
        size -= 0.5
    return size
