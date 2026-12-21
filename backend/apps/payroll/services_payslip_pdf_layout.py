"""The payslip page, section by section (reportlab Platypus flowables), in the approved "premium enterprise" design.

A white A4 portrait page: the header (company logo, company details, PAYSLIP banner) over the brand accent bar, then rounded sections
with soft-blue headings: employee & payroll details, attendance & payment summary, earnings & deductions (two panels, no lines
between items), the net salary banner, and the year-to-date summary beside the employer contributions. Flowables let a long payslip
run onto further pages without clipping. Design tokens and fonts: services_payslip_pdf_theme.
"""
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Spacer, Table

from apps.payroll.services_payslip_pdf_format import format_inr
from apps.payroll.services_payslip_pdf_header import BrandBar, PayslipHeader
from apps.payroll.services_payslip_pdf_icons import draw_icon
from apps.payroll.services_payslip_pdf_panels import SalaryPanels, Section, SideBySide, draw_box, draw_caps
from apps.payroll.services_payslip_pdf_theme import (
    CONTENT_WIDTH, HEADING_BG, NET_GRADIENT, PAD_X, SECTION_GAP, SEMIBOLD, WHITE, fit_size, no_padding, para,
    register_fonts, table_style,
)

__all__ = ['earnings_and_deductions', 'employee_details', 'attendance_summary', 'header', 'net_salary', 'register_fonts',
           'ytd_and_employer']

BODY_WIDTH = CONTENT_WIDTH - 2 * PAD_X


def header(company: dict, document) -> list:
    """`company` is company_header_details()'s result. No logo, or one that cannot be read: the company details stand alone."""
    return [PayslipHeader(company, document), Spacer(1, 4 * mm), BrandBar(company.get('accents')), Spacer(1, 4.5 * mm)]


def _grid(pairs: list, widths: list) -> Table:
    """(label, value) pairs, len(widths) to a row: label small and grey above the value; long values wrap inside their cell."""
    columns = len(widths)
    cells = [[para(label, 'label'), para(value, 'value')] for label, value in pairs]
    cells += [''] * (-len(cells) % columns)
    table = Table([cells[i:i + columns] for i in range(0, len(cells), columns)], colWidths=widths)
    table.setStyle(table_style([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'), *no_padding(),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2.5 * mm), ('TOPPADDING', (0, 0), (-1, -1), 1.4 * mm),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1.6 * mm),
    ]))
    return table


def employee_details(document) -> list:
    grid = _grid(document.employee_fields, [BODY_WIDTH / 4] * 4)
    return [Section('Employee & Payroll Details', 'employee', grid), Spacer(1, SECTION_GAP)]


def attendance_summary(document) -> list:
    """Pay month, working days, paid days and LOP days on one row, in the same four columns as the employee details above."""
    grid = _grid(document.attendance, [BODY_WIDTH / 4] * 4)
    return [Section('Attendance & Payment Summary', 'calendar', grid), Spacer(1, SECTION_GAP)]


def earnings_and_deductions(document) -> list:
    return [SalaryPanels.from_document(document), Spacer(1, SECTION_GAP)]


# ─── Net salary ──────────────────────────────────────────────────────────────

class NetBanner(Flowable):
    """The strongest element on the page: a navy-to-blue banner with the stored net pay on the left and the same amount in words
    on the right, divided by a faint rule."""

    MIN_HEIGHT, RADIUS, LEFT_SHARE = 21 * mm, 3 * mm, 0.47

    def __init__(self, net_pay, words: str):
        super().__init__()
        self.net_pay, self.words = net_pay, para(words, 'words')
        self.width = CONTENT_WIDTH
        self.divider_x = self.width * self.LEFT_SHARE

    def wrap(self, available_width, available_height):
        self.words.wrap(self.width - self.divider_x - 12 * mm, available_height)
        self.height = max(self.MIN_HEIGHT, self.words.height + 15 * mm)
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()
        clip = c.beginPath()
        clip.roundRect(0, 0, self.width, self.height, self.RADIUS)
        c.clipPath(clip, stroke=0, fill=0)
        c.linearGradient(0, 0, self.width, 0, NET_GRADIENT, positions=[0, 0.55, 1], extend=True)
        c.restoreState()
        self._draw_amount(c)
        c.saveState()
        c.setStrokeColor(WHITE)
        c.setStrokeAlpha(0.35)
        c.setLineWidth(0.6)
        c.line(self.divider_x, 4 * mm, self.divider_x, self.height - 4 * mm)
        c.restoreState()
        self._draw_words(c)

    def _draw_amount(self, c) -> None:
        middle = self.height / 2
        c.saveState()
        c.setStrokeColor(WHITE)
        c.setStrokeAlpha(0.45)
        c.setLineWidth(0.6)
        c.circle(6 * mm + 5 * mm, middle, 5 * mm, stroke=1, fill=0)
        c.restoreState()
        draw_icon(c, 'wallet', 11 * mm - 2.6 * mm, middle - 2.6 * mm, 5.2 * mm, WHITE, stroke=0.8)
        x = 20 * mm
        amount = format_inr(self.net_pay)
        size = fit_size(amount, SEMIBOLD, 20, self.divider_x - x - 4 * mm, 12)
        c.saveState()
        c.setFillAlpha(0.85)
        draw_caps(c, x, middle + 1.2 * mm, 4 * mm, 'NET SALARY PAYABLE', size=6.8, colour=WHITE, char_space=0.8)
        c.restoreState()
        draw_caps(c, x, middle - 6.4 * mm, 7.2 * mm, amount, size=size, colour=WHITE)

    def _draw_words(self, c) -> None:
        x = self.divider_x + 6 * mm
        block = 4 * mm + 1.4 * mm + self.words.height
        bottom = (self.height - block) / 2
        self.words.drawOn(c, x, bottom)
        c.saveState()
        c.setFillAlpha(0.85)
        draw_caps(c, x, bottom + self.words.height + 1.4 * mm, 4 * mm, 'AMOUNT IN WORDS', size=6.8, colour=WHITE, char_space=0.8)
        c.restoreState()


def net_salary(document) -> list:
    return [NetBanner(document.net_pay, document.net_pay_in_words), Spacer(1, SECTION_GAP)]


# ─── Year to date and employer contributions ─────────────────────────────────

class RowList(Flowable):
    """Label/value rows with no lines between them, and an optional total on a soft-blue band (the employer total). With a
    total, a section stretched to its neighbour's height keeps the total on its bottom edge, level with the neighbour's last row."""

    ROW, TOTAL = 5.9 * mm, 7 * mm

    def __init__(self, rows: list, total: tuple | None = None):
        super().__init__()
        self.rows, self.total = rows, total
        self.fills_height = total is not None

    def wrap(self, available_width, available_height):
        self.width = available_width
        self.height = self.ROW * len(self.rows) + ((self.TOTAL + 1.2 * mm) if self.total else 0)
        return self.width, self.height

    def draw(self):
        c, y = self.canv, self.height
        for label, value in self.rows:
            y -= self.ROW
            self._pair(c, y, self.ROW, para(label, 'row_label'), para(value, 'row_value'))
        if self.total:
            draw_box(c, 0, 0, self.width, self.TOTAL, bands=[(0, self.TOTAL, HEADING_BG)])
            self._pair(c, 0, self.TOTAL, para(self.total[0], 'total'), para(self.total[1], 'total_amount'), inset=2.5 * mm)

    def _pair(self, c, bottom: float, height: float, label, value, inset: float = 0) -> None:
        value_width = 38 * mm
        label.wrap(self.width - value_width - 2 * inset, height)
        value.wrap(value_width, height)
        label.drawOn(c, inset, bottom + (height - label.height) / 2)
        value.drawOn(c, self.width - value_width - inset, bottom + (height - value.height) / 2)


def _ytd_section(ytd, width: float) -> Section:
    periods = f'{ytd.periods} ({ytd.range_label})' if ytd.range_label else str(ytd.periods)
    rows = [('YTD Gross Earnings', format_inr(ytd.gross)), ('YTD Income Tax (TDS)', format_inr(ytd.income_tax)),
            ('YTD Net Pay', format_inr(ytd.net)), ('Payroll Periods', periods)]
    return Section('Year-to-Date Summary', 'chart', RowList(rows), width=width, aside=ytd.fy_label)


def _employer_section(document, width: float) -> Section:
    rows = [(line.label, format_inr(line.amount)) for line in document.employer_lines]
    body = RowList(rows, total=('Total Contribution', format_inr(document.employer_total)))
    return Section('Employer Contributions', 'layers', body, width=width, aside='Not part of take-home pay')


def ytd_and_employer(document) -> list:
    """Year to date (left) and employer contributions (right) at one height. Either is left out when there is nothing on record
    for it; the other then takes the full width."""
    gap = 5 * mm
    has_both = document.ytd is not None and bool(document.employer_lines)
    width = (CONTENT_WIDTH - gap) / 2 if has_both else CONTENT_WIDTH
    sections = []
    if document.ytd is not None:
        sections.append(_ytd_section(document.ytd, width))
    if document.employer_lines:
        sections.append(_employer_section(document, width))
    if has_both:
        return [SideBySide(*sections, gap=gap)]
    return sections
