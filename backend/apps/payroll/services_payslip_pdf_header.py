"""The payslip's header and the brand accent bar under it.

Three parts: the company's own logo (as uploaded, transparent padding trimmed, proportions kept), the company's name and contact
lines with outline icons, and a dark-blue PAYSLIP banner over the pay month and pay date. With no usable logo the company details
move to the left edge. The email and website are links when they are well formed.
"""
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable, Paragraph

from apps.payroll.services_payslip_pdf_icons import draw_icon
from apps.payroll.services_payslip_pdf_panels import draw_caps
from apps.payroll.services_payslip_pdf_theme import (
    BORDER, CONTENT_WIDTH, DARK_BLUE, NAVY, NEUTRAL_ACCENTS, REGULAR, SECONDARY, SEMIBOLD, STYLES, WHITE, fit_size, para,
)

LOGO_MAX_WIDTH, LOGO_MAX_HEIGHT = 45 * mm, 25 * mm
RIGHT_WIDTH = 52 * mm
COLUMN_GAP = 4.5 * mm
BANNER_HEIGHT = 9.5 * mm
META_ROW = 4.7 * mm
CONTACT_ICON = 3.1 * mm
NAME_SIZE, NAME_MIN_SIZE = 12.5, 10
_DOMAIN = re.compile(r'^[\w-]+(\.[\w-]+)+(/\S*)?$')


def website_url(website: str) -> str:
    """A link target for the company's website as entered ('www.example.com' becomes https://www.example.com); '' when it does
    not look like a web address, so free text is printed but never linked."""
    text = website.strip()
    if re.match(r'^https?://\S+$', text, re.IGNORECASE):
        return text
    return f'https://{text}' if _DOMAIN.match(text) else ''


class PayslipHeader(Flowable):
    """Logo | company name and contact lines | PAYSLIP banner with the pay month and pay date, each part centred vertically.
    `company` is company_header_details()'s result; `document` needs month_label and pay_date."""

    def __init__(self, company: dict, document):
        super().__init__()
        self.company, self.document = company, document
        self.width = CONTENT_WIDTH
        logo = company.get('logo')
        self.logo_reader, self.logo_size = None, (0, 0)
        if logo:
            image_width, image_height = logo[1].getSize()
            scale = min(LOGO_MAX_WIDTH / image_width, LOGO_MAX_HEIGHT / image_height)
            self.logo_reader, self.logo_size = logo[1], (image_width * scale, image_height * scale)
        self.middle_x = self.logo_size[0] + 2 * COLUMN_GAP if self.logo_reader else 0
        self.middle_width = self.width - self.middle_x - RIGHT_WIDTH - 2 * COLUMN_GAP
        self.meta = [('Pay Month', document.month_label)] + ([('Pay Date', document.pay_date)] if document.pay_date else [])
        self.name_paragraph, self.contacts = None, []

    def _contact_lines(self) -> list:
        """(icon, text, link) for each contact detail on record: location, email, website."""
        email, website = self.company.get('email', ''), self.company.get('website', '')
        lines = [('location', self.company.get('location', ''), ''),
                 ('email', email, f'mailto:{email}' if re.fullmatch(r'[^@\s]+@[^@\s]+', email or '') else ''),
                 ('website', website, website_url(website or ''))]
        return [line for line in lines if line[1]]

    def wrap(self, available_width, available_height):
        name = self.company.get('name', '')
        text_width = self.middle_width
        if name:
            size = fit_size(name, SEMIBOLD, NAME_SIZE, text_width, NAME_MIN_SIZE)
            style = ParagraphStyle('company_fit', parent=STYLES['company'], fontSize=size, leading=size * 1.22)
            self.name_paragraph = Paragraph(escape(name), style)
            self.name_paragraph.wrap(text_width, available_height)
        self.contacts = []
        for icon, text, link in self._contact_lines():
            paragraph = para(text, 'contact')
            paragraph.wrap(text_width - CONTACT_ICON - 1.8 * mm, available_height)
            self.contacts.append((icon, paragraph, text, link))
        self.middle_height = ((self.name_paragraph.height + 1.8 * mm) if self.name_paragraph else 0) + sum(
            contact[1].height + 1.1 * mm for contact in self.contacts)
        self.right_height = BANNER_HEIGHT + 2 * mm + META_ROW * len(self.meta)
        self.height = max(self.logo_size[1], self.middle_height, self.right_height)
        return self.width, self.height

    def draw(self):
        c = self.canv
        if self.logo_reader:
            width, height = self.logo_size
            c.drawImage(self.logo_reader, 0, (self.height - height) / 2, width=width, height=height, mask='auto')
            self._divider(c, width + COLUMN_GAP)
        self._draw_middle(c)
        self._divider(c, self.width - RIGHT_WIDTH - COLUMN_GAP)
        self._draw_right(c)

    def _divider(self, c, x: float) -> None:
        c.saveState()
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.6)
        c.line(x, self.height * 0.1, x, self.height * 0.9)
        c.restoreState()

    def _draw_middle(self, c) -> None:
        y = self.height - (self.height - self.middle_height) / 2
        if self.name_paragraph:
            y -= self.name_paragraph.height
            self.name_paragraph.drawOn(c, self.middle_x, y)
            y -= 1.8 * mm
        for icon, paragraph, text, link in self.contacts:
            y -= paragraph.height
            first_line_middle = y + paragraph.height - paragraph.style.leading / 2 - 0.4
            draw_icon(c, icon, self.middle_x, first_line_middle - CONTACT_ICON / 2, CONTACT_ICON, DARK_BLUE, stroke=0.6)
            text_x = self.middle_x + CONTACT_ICON + 1.8 * mm
            paragraph.drawOn(c, text_x, y)
            if link:
                text_width = stringWidth(text, REGULAR, paragraph.style.fontSize)
                c.linkURL(link, (text_x, y, text_x + min(text_width, paragraph.width), y + paragraph.height), relative=1, thickness=0)
            y -= 1.1 * mm

    def _draw_right(self, c) -> None:
        x = self.width - RIGHT_WIDTH
        top = self.height - (self.height - self.right_height) / 2
        banner_bottom = top - BANNER_HEIGHT
        c.saveState()
        c.setFillColor(DARK_BLUE)
        c.roundRect(x, banner_bottom, RIGHT_WIDTH, BANNER_HEIGHT, 2 * mm, stroke=0, fill=1)
        c.restoreState()
        size, spacing = 13, 3.2
        text_width = c.stringWidth('PAYSLIP', SEMIBOLD, size) + spacing * 6
        draw_caps(c, x + (RIGHT_WIDTH - text_width) / 2, banner_bottom, BANNER_HEIGHT, 'PAYSLIP', size=size, colour=WHITE,
                  char_space=spacing)
        y = banner_bottom - 2 * mm
        for label, value in self.meta:
            y -= META_ROW
            draw_caps(c, x + 1 * mm, y, META_ROW, label, size=7, colour=SECONDARY, font=REGULAR)
            draw_caps(c, x + RIGHT_WIDTH - 1 * mm, y, META_ROW, value, size=7.9, colour=NAVY, align='right')


class BrandBar(Flowable):
    """A thin full-width accent bar: the logo's own colours as equal segments, or a navy-to-blue blend when the logo gives none."""

    HEIGHT = 1.3 * mm

    def __init__(self, accents: list):
        super().__init__()
        self.accents = accents or []
        self.width, self.height = CONTENT_WIDTH, self.HEIGHT

    def wrap(self, available_width, available_height):
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()
        clip = c.beginPath()
        clip.roundRect(0, 0, self.width, self.height, self.height / 2)
        c.clipPath(clip, stroke=0, fill=0)
        if len(self.accents) >= 2:
            segment = self.width / len(self.accents)
            for index, colour in enumerate(self.accents):
                c.setFillColor(colors.HexColor(colour))
                c.rect(index * segment, 0, segment + 0.3, self.height, stroke=0, fill=1)
        else:
            c.linearGradient(0, 0, self.width, 0, [colors.HexColor(colour) for colour in NEUTRAL_ACCENTS], extend=True)
        c.restoreState()
