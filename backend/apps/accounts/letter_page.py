"""The parts of a letter that repeat on every page: the banner, the footer band and the page number."""
import logging
from io import BytesIO

import requests
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader

from apps.accounts.letter_text import plain

logger = logging.getLogger(__name__)

FETCH_TIMEOUT_SECONDS = 8
MAX_IMAGE_BYTES = 5 * 1024 * 1024
FONTS = {'sans': ('Helvetica', 'Helvetica-Bold'), 'serif': ('Times-Roman', 'Times-Bold')}
FOOTER_CLEARANCE_MM = 10
BANNER_CLEARANCE_MM = 8


def read_image(field):
    """An ImageReader for an uploaded image field, or None when there is none or it cannot be read as an image."""
    if not field:
        return None
    try:
        try:
            with field.open('rb') as handle:
                data = handle.read()
        except NotImplementedError:  # remote storage (ImageKit) cannot be read back; fetch it from its own URL
            response = requests.get(field.url, timeout=FETCH_TIMEOUT_SECONDS)
            response.raise_for_status()
            data = response.content
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError('image too large')
        reader = ImageReader(BytesIO(data))
        reader.getSize()
        return reader
    except Exception:  # noqa: BLE001 - a broken banner must never stop a letter from being drawn; the letter just prints without it
        logger.warning('A letter page image could not be read.', exc_info=True)
        return None


def _hex(value: str):
    from reportlab.lib.colors import HexColor
    return HexColor(value)


class PageFrame:
    """Draws one page's banner, footer and page number; `top_margin`/`bottom_margin` tell the body where it may start and stop."""
    def __init__(self, design, context: dict):
        self.design = design
        self.context = context
        self.banner = read_image(design.banner_image) if design else None
        self.footer_image = read_image(design.footer_image) if design else None
        self.regular, self.bold = FONTS.get(design.font if design else 'serif', FONTS['serif'])
        self.banner_height = (design.banner_height_mm if design and self.banner else 0) * mm
        self.footer_height = (design.footer_height_mm if design and (self.footer_image or design.footer_columns) else 0) * mm
        self.side = (design.margin_side_mm if design else 22) * mm

    def top_margin(self, is_first_page: bool) -> float:
        shows_banner = self.banner and (is_first_page or not self.design.banner_first_page_only)
        return (self.banner_height if shows_banner else 0) + BANNER_CLEARANCE_MM * mm + (0 if shows_banner else 6 * mm)

    def bottom_margin(self) -> float:
        return self.footer_height + FOOTER_CLEARANCE_MM * mm

    def draw(self, canvas, doc) -> None:
        width, height = A4
        is_first = doc.page == 1
        if self.banner and (is_first or not self.design.banner_first_page_only):
            canvas.drawImage(self.banner, 0, height - self.banner_height, width=width, height=self.banner_height,
                             preserveAspectRatio=True, anchor='n', mask='auto')
        if self.footer_height:
            self._draw_footer(canvas, width)
        if self.design is None or self.design.show_page_number:
            canvas.setFont(self.regular, 8)
            canvas.setFillGray(0.4)
            canvas.drawRightString(width - self.side, self.footer_height + 4 * mm, f'Page {doc.page}')

    def _draw_footer(self, canvas, width: float) -> None:
        design = self.design
        if self.footer_image:
            canvas.drawImage(self.footer_image, 0, 0, width=width, height=self.footer_height, preserveAspectRatio=True, anchor='s', mask='auto')
            return
        canvas.setFillColor(_hex(design.footer_bg))
        canvas.rect(0, 0, width, self.footer_height, stroke=0, fill=1)
        columns = design.footer_columns
        if not columns:
            return
        step = (width - 2 * self.side) / len(columns)
        canvas.setFillColor(_hex(design.footer_text))
        for index, column in enumerate(columns):
            x = self.side + index * step
            y = self.footer_height - 7 * mm
            canvas.setFont(self.bold, 8)
            canvas.drawString(x, y, plain(column.get('title', ''), self.context))
            canvas.setFont(self.regular, 7.5)
            for line in column.get('lines', []):
                y -= 3.6 * mm
                canvas.drawString(x, y, plain(line, self.context))
