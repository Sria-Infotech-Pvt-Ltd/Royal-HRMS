"""The payslip's containers: a rounded section with a soft-blue heading strip, two sections side by side at one height, and the
earnings/deductions panels, which can continue on the next page.

All of them are Platypus flowables drawn straight onto the canvas, so the corners, heading strips and total rows are exact, and
every word stays real, selectable text.
"""
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from apps.payroll.services_payslip_pdf_format import RUPEE_SIGN, format_inr
from apps.payroll.services_payslip_pdf_icons import draw_icon
from apps.payroll.services_payslip_pdf_theme import (
    BORDER, CONTENT_WIDTH, DARK_BLUE, HEADING_BG, HEADING_HEIGHT, ICON_SIZE, NAVY, PAD_X, RADIUS, SECONDARY, SECTION_BG, SEMIBOLD,
    REGULAR, WHITE, fit_text, para,
)

BODY_PAD_TOP, BODY_PAD_BOTTOM = 2.6 * mm, 2.8 * mm
CAP_HEIGHT = 0.727   # Inter's capital height, as a fraction of the font size: centres one line of capitals in a band
TITLE_SIZE, ASIDE_SIZE = 7.6, 6.6


def draw_caps(c, x: float, band_bottom: float, band_height: float, text: str, *, size: float, colour, font=SEMIBOLD,
              align: str = 'left', char_space: float = 0.0) -> None:
    """One line of text centred vertically in a band, left- or right-aligned at `x`."""
    baseline = band_bottom + (band_height - CAP_HEIGHT * size) / 2
    c.setFont(font, size)
    c.setFillColor(colour)
    if align == 'right':
        x -= c.stringWidth(text, font, size) + char_space * max(len(text) - 1, 0)
    c.drawString(x, baseline, text, charSpace=char_space)


def _rounded_clip(c, x: float, y: float, width: float, height: float) -> None:
    clip = c.beginPath()
    clip.roundRect(x, y, width, height, RADIUS)
    c.clipPath(clip, stroke=0, fill=0)


def draw_box(c, x: float, y: float, width: float, height: float, bands=()) -> None:
    """A white rounded box with a light border; `bands` are (bottom, height, colour) strips filled inside its rounded corners."""
    c.saveState()
    c.setFillColor(WHITE)
    c.roundRect(x, y, width, height, RADIUS, stroke=0, fill=1)
    if bands:
        _rounded_clip(c, x, y, width, height)
        for bottom, band_height, colour in bands:
            c.setFillColor(colour)
            c.rect(x, bottom, width, band_height, stroke=0, fill=1)
    c.restoreState()
    c.saveState()
    c.setStrokeColor(BORDER)
    c.setLineWidth(0.6)
    c.roundRect(x, y, width, height, RADIUS, stroke=1, fill=0)
    c.restoreState()


def draw_container(c, width: float, height: float, title: str, icon: str, aside: str = '') -> None:
    """A section's rounded box and its heading strip: icon, title in capitals and an optional note on the right."""
    strip_bottom = height - HEADING_HEIGHT
    draw_box(c, 0, 0, width, height, bands=[(strip_bottom, HEADING_HEIGHT, HEADING_BG)])
    draw_icon(c, icon, PAD_X, strip_bottom + (HEADING_HEIGHT - ICON_SIZE) / 2, ICON_SIZE, DARK_BLUE)
    title_x, title_text, char_space = PAD_X + ICON_SIZE + 2.2 * mm, title.upper(), 0.45
    draw_caps(c, title_x, strip_bottom, HEADING_HEIGHT, title_text, size=TITLE_SIZE, colour=NAVY, char_space=char_space)
    if aside:
        title_width = c.stringWidth(title_text, SEMIBOLD, TITLE_SIZE) + char_space * (len(title_text) - 1)
        text = fit_text(aside, REGULAR, ASIDE_SIZE, width - PAD_X - (title_x + title_width + 4 * mm))
        draw_caps(c, width - PAD_X, strip_bottom, HEADING_HEIGHT, text, size=ASIDE_SIZE, colour=SECONDARY, font=REGULAR,
                  align='right')


class Section(Flowable):
    """A rounded section: the heading strip over one body flowable (a grid or a list of rows). `min_height` lets a section
    beside it make the two the same height."""

    def __init__(self, title: str, icon: str, body, width: float = CONTENT_WIDTH, aside: str = ''):
        super().__init__()
        self.title, self.icon, self.body, self.width, self.aside = title, icon, body, width, aside
        self.min_height = 0
        self.body_height = 0

    def wrap(self, available_width, available_height):
        _, self.body_height = self.body.wrap(self.width - 2 * PAD_X, available_height)
        self.height = max(HEADING_HEIGHT + BODY_PAD_TOP + self.body_height + BODY_PAD_BOTTOM, self.min_height)
        return self.width, self.height

    def draw(self):
        draw_container(self.canv, self.width, self.height, self.title, self.icon, self.aside)
        area = self.height - HEADING_HEIGHT - BODY_PAD_TOP - BODY_PAD_BOTTOM
        if getattr(self.body, 'fills_height', False) and area > self.body_height:
            self.body.height = self.body_height = area   # a stretched section: the body's last line sits on the bottom edge
        self.body.drawOn(self.canv, PAD_X, self.height - HEADING_HEIGHT - BODY_PAD_TOP - self.body_height)


class SideBySide(Flowable):
    """Two sections next to each other, stretched to the taller one's height so their borders line up."""

    def __init__(self, left: Section, right: Section, gap: float):
        super().__init__()
        self.left, self.right, self.gap = left, right, gap

    def wrap(self, available_width, available_height):
        self.left.min_height = self.right.min_height = 0
        height = max(self.left.wrap(available_width, available_height)[1], self.right.wrap(available_width, available_height)[1])
        self.left.min_height = self.right.min_height = height
        self.left.wrap(available_width, available_height)
        self.right.wrap(available_width, available_height)
        self.width, self.height = self.left.width + self.gap + self.right.width, height
        return self.width, self.height

    def draw(self):
        self.left.drawOn(self.canv, 0, 0)
        self.right.drawOn(self.canv, self.left.width + self.gap, 0)


# ─── Earnings and deductions ─────────────────────────────────────────────────

PANEL_GAP = 5 * mm
PANEL_WIDTH = (CONTENT_WIDTH - 2 * PAD_X - PANEL_GAP) / 2
AMOUNT_WIDTH = 27 * mm
CELL_PAD = 3 * mm
ROW_PAD = 1.3 * mm
HEAD_ROW, TOTAL_ROW = 6.4 * mm, 7.4 * mm
LABEL_WIDTH = PANEL_WIDTH - AMOUNT_WIDTH - 2 * CELL_PAD - 2 * mm


class SalaryPanels(Flowable):
    """Earnings (left) and deductions (right) as two equal panels in the "Earnings & deductions" section, with no lines between
    the items. Rows are paired by position, so both panels are the same height and the two totals sit level however many items
    each side has. A long list continues on the next page between rows: the heading and the panel headers repeat there and the
    totals print once, at the end."""

    def __init__(self, rows: list, totals: tuple, show_totals: bool = True, continued: bool = False):
        super().__init__()
        self.rows, self.totals = rows, totals
        self.show_totals, self.continued = show_totals, continued
        self.width = CONTENT_WIDTH
        self.cells, self.row_heights = [], []

    @classmethod
    def from_document(cls, document) -> 'SalaryPanels':
        earnings, deductions = document.earnings, document.deductions
        rows = []
        for index in range(max(len(earnings), len(deductions), 1)):
            earning = earnings[index] if index < len(earnings) else None
            deduction = deductions[index] if index < len(deductions) else None
            if not deductions and index == 0:
                deduction = 'No deductions this period'
            rows.append((earning, deduction))
        return cls(rows, (document.gross_earnings, document.total_deductions))

    def _cell(self, item):
        if item is None:
            return None
        if isinstance(item, str):
            return para(item, 'cell_muted'), None
        return para(item.label, 'cell'), para(format_inr(item.amount, with_symbol=False), 'amount')

    def _tail_height(self) -> float:
        return TOTAL_ROW if self.show_totals else 0

    def wrap(self, available_width, available_height):
        self.cells = [(self._cell(left), self._cell(right)) for left, right in self.rows]
        self.row_heights = []
        for pair in self.cells:
            heights = [cell[0].wrap(LABEL_WIDTH, available_height)[1] for cell in pair if cell]
            for cell in pair:
                if cell and cell[1] is not None:
                    cell[1].wrap(AMOUNT_WIDTH, available_height)
            self.row_heights.append(max(heights, default=0) + 2 * ROW_PAD)
        self.height = (HEADING_HEIGHT + BODY_PAD_TOP + HEAD_ROW + sum(self.row_heights) + self._tail_height() + BODY_PAD_BOTTOM)
        return self.width, self.height

    def split(self, available_width, available_height):
        self.wrap(available_width, available_height)
        used, fits = HEADING_HEIGHT + BODY_PAD_TOP + HEAD_ROW + BODY_PAD_BOTTOM, 0
        for row_height in self.row_heights:
            if used + row_height > available_height:
                break
            used, fits = used + row_height, fits + 1
        if fits == len(self.rows) and used + self._tail_height() <= available_height:
            return [self]
        if fits == len(self.rows):
            fits -= 1   # never leave the totals on a page of their own
        if fits <= 0:
            return []
        first = SalaryPanels(self.rows[:fits], self.totals, show_totals=False, continued=self.continued)
        rest = SalaryPanels(self.rows[fits:], self.totals, show_totals=self.show_totals, continued=True)
        return [first, rest]

    def draw(self):
        c = self.canv
        title = 'Earnings & Deductions (continued)' if self.continued else 'Earnings & Deductions'
        draw_container(c, self.width, self.height, title, 'banknote')
        top = self.height - HEADING_HEIGHT - BODY_PAD_TOP
        panel_height = HEAD_ROW + sum(self.row_heights) + (TOTAL_ROW if self.show_totals else 0)
        gross, deducted = self.totals
        for side, (x, heading, total_label, total) in enumerate((
            (PAD_X, 'EARNINGS', 'Gross Earnings', gross),
            (PAD_X + PANEL_WIDTH + PANEL_GAP, 'DEDUCTIONS', 'Total Deductions', deducted),
        )):
            self._draw_panel(c, x, top, panel_height, heading, [pair[side] for pair in self.cells], (total_label, total))

    def _draw_panel(self, c, x: float, top: float, height: float, heading: str, cells: list, total: tuple) -> None:
        bands = [(top - HEAD_ROW, HEAD_ROW, SECTION_BG)]
        if self.show_totals:
            bands.append((top - height, TOTAL_ROW, HEADING_BG))
        draw_box(c, x, top - height, PANEL_WIDTH, height, bands)
        draw_caps(c, x + CELL_PAD, top - HEAD_ROW, HEAD_ROW, heading, size=6.8, colour=NAVY, char_space=0.5)
        draw_caps(c, x + PANEL_WIDTH - CELL_PAD, top - HEAD_ROW, HEAD_ROW, f'AMOUNT ({RUPEE_SIGN})', size=6.8, colour=NAVY,
                  align='right', char_space=0.5)
        y = top - HEAD_ROW
        for cell, row_height in zip(cells, self.row_heights):
            if cell:
                label, amount = cell
                label.drawOn(c, x + CELL_PAD, y - ROW_PAD - label.height)
                if amount is not None:
                    amount.drawOn(c, x + PANEL_WIDTH - CELL_PAD - AMOUNT_WIDTH, y - ROW_PAD - amount.height)
            y -= row_height
        if self.show_totals:
            label, value = para(total[0], 'total'), para(format_inr(total[1]), 'total_amount')
            label.wrap(LABEL_WIDTH, TOTAL_ROW)
            value.wrap(AMOUNT_WIDTH + 2 * mm, TOTAL_ROW)
            bottom = top - height + (TOTAL_ROW - label.height) / 2
            label.drawOn(c, x + CELL_PAD, bottom)
            value.drawOn(c, x + PANEL_WIDTH - CELL_PAD - AMOUNT_WIDTH - 2 * mm, bottom)
