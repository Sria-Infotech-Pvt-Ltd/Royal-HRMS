"""The certificate page: a landscape A4 with a drawn gold frame, a seal and a row of company values, plus the two heading styles a
certificate uses (large spaced capitals, and a flowing script line for the name).

Everything is drawn as vectors, so it stays sharp at any zoom and needs no image files. The company logo (the design's banner image) and the
values row (the design's footer columns) come from the page design, so HR changes them in Settings; no name or wording is fixed here.
"""
import logging
import math
import re
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import FILL_EVEN_ODD
from reportlab.platypus import Flowable

from apps.accounts.letter_text import fill_text, plain

logger = logging.getLogger(__name__)

PAGE = landscape(A4)
FONT_DIR = Path(__file__).parent / 'fonts'   # SIL Open Font License, see fonts/NOTICE.txt and fonts/OFL.txt
# What a certificate design may pick: key -> (label shown to HR, font file, built-in fallback). All files are bundled in fonts/.
TITLE_FONTS = {'playfair': ('Playfair Display', 'PlayfairDisplay.ttf', 'Times-Roman'), 'cormorant': ('Cormorant Garamond', 'CormorantGaramond.ttf', 'Times-Roman'),
               'cinzel': ('Cinzel', 'Cinzel.ttf', 'Times-Roman'), 'times': ('Times', '', 'Times-Roman')}
SCRIPT_FONTS = {'great_vibes': ('Great Vibes', 'GreatVibes-Regular.ttf', 'Times-Italic'), 'allura': ('Allura', 'Allura-Regular.ttf', 'Times-Italic'),
                'parisienne': ('Parisienne', 'Parisienne-Regular.ttf', 'Times-Italic'), 'italic': ('Times Italic', '', 'Times-Italic')}
VALUES_FONTS = {'josefin': ('Josefin Sans', 'JosefinSans.ttf', 'Helvetica'), 'montserrat': ('Montserrat', 'Montserrat.ttf', 'Helvetica'),
                'times': ('Times', '', 'Times-Roman')}
# Frame and seal colours: four stops top to bottom for the frame, light and dark for the seal.
FRAME_COLOURS = {
    'gold': ('Gold', ('#fff200', '#d9a300', '#a8691f', '#6b3e1d'), ('#fbe9a0', '#b9892a')),
    'silver': ('Silver', ('#f5f7fa', '#b9c0cb', '#8590a0', '#4b5563'), ('#f1f4f8', '#8f9aaa')),
    'royal': ('Royal blue', ('#7fb2ff', '#2f66c8', '#1b3f8f', '#0e2457'), ('#bcd5ff', '#2c5aa8')),
    'emerald': ('Emerald', ('#9be7c4', '#2faa78', '#1b7a54', '#0c4a33'), ('#b6efd6', '#1f8a60')),
    'burgundy': ('Burgundy', ('#f0a0b0', '#b8334f', '#7e1f36', '#44101e'), ('#f3b8c4', '#8f2640')),
}
MAX_COVERS = 24
# Where the name goes on new artwork until HR draws it: the middle band of the page, where certificates carry the recipient's name.
# The thin, tall script most printed certificates use for the recipient's name.
ARTWORK_NAME_FONT = 'parisienne'
DEFAULT_NAME_AREA = {'x': 0.2, 'y': 0.44, 'w': 0.6, 'h': 0.126, 'colour': ''}
DEFAULT_STYLE = {'title_font': 'playfair', 'script_font': 'great_vibes', 'values_font': 'josefin', 'frame': 'gold', 'show_seal': True, 'show_values': True,
                 'inset_top_mm': 34, 'inset_bottom_mm': 38, 'inset_side_mm': 40, 'covers': [], 'name_area': None}
# How far in from the page edge the wording sits when the design has its own background artwork (so it stays inside the artwork's border).
INSET_LIMITS = (10, 90)
VALUE_DOTS = ('#f5b041', '#58b947', '#1f4fa8', '#d81b60', '#555555')
INK = '#111111'
DISPLAY_POINTS = {'sm': 14, 'md': 22, 'lg': 30, 'xl': 56}
DISPLAY_SPACING = {'sm': 1.6, 'md': 5, 'lg': 13, 'xl': 3}
SCRIPT_POINTS = {'sm': 26, 'md': 36, 'lg': 46, 'xl': 56}


def clean_style(value) -> dict:
    """A design's certificate style reduced to known choices, so the drawer never receives anything it does not expect."""
    value = value if isinstance(value, dict) else {}
    out = dict(DEFAULT_STYLE)
    for key, allowed in (('title_font', TITLE_FONTS), ('script_font', SCRIPT_FONTS), ('values_font', VALUES_FONTS), ('frame', FRAME_COLOURS)):
        if value.get(key) in allowed:
            out[key] = value[key]
    for key in ('show_seal', 'show_values'):
        if key in value:
            out[key] = bool(value[key])
    out['covers'] = clean_covers(value.get('covers'))
    named = clean_covers([value.get('name_area')])
    out['name_area'] = named[0] if named else None
    for key in ('inset_top_mm', 'inset_bottom_mm', 'inset_side_mm'):
        try:
            out[key] = min(max(int(value.get(key, out[key])), INSET_LIMITS[0]), INSET_LIMITS[1])
        except (TypeError, ValueError):
            pass
    return out


def _fraction(raw) -> float | None:
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return None
    return min(max(number, 0.0), 1.0) if number == number else None   # a NaN is refused too


def clean_covers(raw) -> list[dict]:
    """The boxes drawn over the artwork to hide text already printed in it: {x, y, w, h} as fractions of the page measured from the top
    left, plus a colour (#rrggbb, or '' to copy the artwork's own colour around the box). Bad boxes are dropped."""
    covers = []
    for item in (raw if isinstance(raw, list) else [])[:MAX_COVERS]:
        if not isinstance(item, dict):
            continue
        x, y, w, h = (_fraction(item.get(key)) for key in ('x', 'y', 'w', 'h'))
        if None in (x, y, w, h) or w < 0.01 or h < 0.01:
            continue
        colour = str(item.get('colour') or '')
        covers.append({'x': x, 'y': y, 'w': min(w, 1 - x), 'h': min(h, 1 - y), 'colour': colour if re.fullmatch(r'#[0-9a-fA-F]{6}', colour) else ''})
    return covers


def draw_name(canvas, box: dict, name: str, font: str, colour: str, width: float, height: float) -> None:
    """The employee's name, centred in the chosen box and as large as fits it (one line)."""
    text = str(name or '').strip()
    if not text:
        return
    box_w, box_h = box['w'] * width, box['h'] * height
    size = box_h * 0.78
    while size > 8 and pdfmetrics.stringWidth(text, font, size) > box_w * 0.96:
        size -= 1
    left = box['x'] * width + (box_w - pdfmetrics.stringWidth(text, font, size)) / 2
    baseline = height - (box['y'] + box['h']) * height + (box_h - size * 0.7) / 2
    canvas.setFillColor(HexColor(colour))
    canvas.setFont(font, size)
    canvas.drawString(left, baseline, text)


def _surrounding_colour(image, box: dict) -> str:
    """The colour of the artwork just outside a box (the middle value of points on a thin ring around it), so the cover blends into the
    background. The middle value, not the average, so a stray letter or border line next to the box does not tint the cover."""
    try:
        picture = image._image.convert('RGB')   # the PIL picture behind reportlab's ImageReader
        width, height = picture.size
        pad = max(2, int(min(width, height) * 0.006))
        left, top = int(box['x'] * width), int(box['y'] * height)
        right, bottom = int((box['x'] + box['w']) * width), int((box['y'] + box['h']) * height)
        steps = [i / 7 for i in range(8)]
        points = [(left + (right - left) * t, y) for t in steps for y in (top - pad, bottom + pad)]
        points += [(x, top + (bottom - top) * t) for t in steps for x in (left - pad, right + pad)]
        ring = [picture.getpixel((int(min(max(px, 0), width - 1)), int(min(max(py, 0), height - 1)))) for px, py in points]
        middle = [sorted(pixel[i] for pixel in ring)[len(ring) // 2] for i in range(3)]
        return '#%02x%02x%02x' % tuple(middle)
    except Exception:  # noqa: BLE001 - never fail a certificate over a colour guess; white is the safe fallback
        return '#ffffff'


def register_font(key: str, table: dict) -> str:
    """The reportlab name of a bundled font, registered on first use; the built-in stand-in is used if the file is missing."""
    label, file_name, fallback = table[key]
    if not file_name:
        return fallback
    name = f'cert_{key}'
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    try:
        pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file_name)))
        return name
    except Exception:  # noqa: BLE001 - a missing font must not stop the certificate; the stand-in is drawn instead
        logger.warning('The certificate font %s could not be loaded.', label, exc_info=True)
        return fallback


class StyledLine(Flowable):
    """One line of centred (or aligned) text with its own font, size, colour and letter spacing."""

    def __init__(self, text: str, font: str, size: float, colour: str, spacing: float = 0, align: str = 'center', space_after: float = 4):
        super().__init__()
        self.text, self.font, self.size, self.colour = text, font, size, colour
        self.spacing, self.align, self.space_after = spacing, align, space_after

    def _text_width(self) -> float:
        return pdfmetrics.stringWidth(self.text, self.font, self.size) + self.spacing * max(len(self.text) - 1, 0)

    def wrap(self, available_width, available_height):
        self.width = available_width
        self.height = self.size * 1.25 + self.space_after
        return available_width, self.height

    def draw(self):
        x = {'left': 0, 'right': self.width - self._text_width()}.get(self.align, (self.width - self._text_width()) / 2)
        text = self.canv.beginText(x, self.space_after + self.size * 0.15)
        text.setFont(self.font, self.size)
        text.setFillColor(HexColor(self.colour))
        text.setCharSpace(self.spacing)
        text.textOut(self.text)
        self.canv.drawText(text)


class SignatureRule(Flowable):
    """The thin line a certificate is signed on, at the right (or left or centre) of the page."""

    def __init__(self, align: str = 'right', length_mm: float = 62):
        super().__init__()
        self.align, self.length = align, length_mm * mm

    def wrap(self, available_width, available_height):
        self.width = available_width
        return available_width, 4

    def draw(self):
        x = {'left': 0, 'center': (self.width - self.length) / 2}.get(self.align, self.width - self.length)
        self.canv.setLineWidth(0.8)
        self.canv.setStrokeColor(HexColor(INK))
        self.canv.line(x, 2, x + self.length, 2)


def heading_flowable(props: dict, context: dict, style: dict, accent: str):
    """The flowable for a 'display' or 'script' heading block (a plain heading is drawn as a paragraph by the letter drawer)."""
    text = fill_text(props['text'], context)
    if props['style'] == 'script':
        return StyledLine(text, register_font(style['script_font'], SCRIPT_FONTS), SCRIPT_POINTS[props['size']], accent, 0, props['align'], space_after=2)
    colour = accent if props['size'] == 'xl' else INK
    font = register_font(style['title_font'], TITLE_FONTS)
    return StyledLine(text.upper(), font, DISPLAY_POINTS[props['size']], colour, DISPLAY_SPACING[props['size']], props['align'], space_after=6)


def _chamfer(x: float, y: float, w: float, h: float, cut: float):
    """The outline of a rectangle with its four corners cut off at 45 degrees (the frame shape of the certificate)."""
    return [(x + cut, y), (x + w - cut, y), (x + w, y + cut), (x + w, y + h - cut), (x + w - cut, y + h), (x + cut, y + h), (x, y + h - cut), (x, y + cut)]


def _path(canvas, points):
    path = canvas.beginPath()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.close()
    return path


def _draw_frame(canvas, stops) -> None:
    """A double band of gradient colour with cut corners, and a fine inner line."""
    width, height = PAGE
    outer = _chamfer(5 * mm, 5 * mm, width - 10 * mm, height - 10 * mm, 9 * mm)
    inner = _chamfer(8.4 * mm, 8.4 * mm, width - 16.8 * mm, height - 16.8 * mm, 7 * mm)
    canvas.saveState()
    ring = _path(canvas, outer)
    ring.moveTo(*inner[0])
    for point in inner[1:]:
        ring.lineTo(*point)
    ring.close()
    canvas.clipPath(ring, stroke=0, fill=0, fillMode=FILL_EVEN_ODD)
    canvas.linearGradient(0, height, 0, 0, [HexColor(stop) for stop in stops], extend=True)
    canvas.restoreState()
    canvas.saveState()
    canvas.setLineWidth(0.5)
    canvas.setStrokeColor(HexColor(stops[1]))
    canvas.drawPath(_path(canvas, _chamfer(10.6 * mm, 10.6 * mm, width - 21.2 * mm, height - 21.2 * mm, 5.5 * mm)), stroke=1, fill=0)
    canvas.restoreState()


def _draw_seal(canvas, cx: float, cy: float, radius: float, light: str, dark: str) -> None:
    """A scalloped medal with two ribbon tails."""
    canvas.saveState()
    for sign in (-1, 1):   # ribbon tails, behind the medal
        tail = [(cx + sign * 0.15 * radius, cy - 0.5 * radius), (cx + sign * 0.95 * radius, cy - 0.35 * radius), (cx + sign * 0.8 * radius, cy - 1.95 * radius),
                (cx + sign * 0.5 * radius, cy - 1.6 * radius), (cx + sign * 0.2 * radius, cy - 1.95 * radius)]
        canvas.saveState()
        canvas.clipPath(_path(canvas, tail), stroke=0, fill=0)
        canvas.linearGradient(cx, cy - 0.4 * radius, cx, cy - 2 * radius, [HexColor(light), HexColor(dark)], extend=True)
        canvas.restoreState()
    scallops = 26
    edge = [(cx + radius * (1 + 0.045 * math.cos(scallops * a)) * math.cos(a), cy + radius * (1 + 0.045 * math.cos(scallops * a)) * math.sin(a))
            for a in (i * 2 * math.pi / 360 for i in range(360))]
    canvas.saveState()
    canvas.clipPath(_path(canvas, edge), stroke=0, fill=0)
    canvas.radialGradient(cx - 0.25 * radius, cy + 0.3 * radius, 1.6 * radius, [HexColor(light), HexColor(dark)], extend=True)
    canvas.restoreState()
    canvas.setStrokeColor(HexColor(dark))
    canvas.setLineWidth(0.6)
    canvas.circle(cx, cy, radius * 0.8, stroke=1, fill=0)
    canvas.saveState()
    inner = canvas.beginPath()
    inner.circle(cx, cy, radius * 0.72)
    canvas.clipPath(inner, stroke=0, fill=0)
    canvas.radialGradient(cx + 0.3 * radius, cy - 0.3 * radius, 1.4 * radius, [HexColor(light), HexColor(dark)], extend=True)
    canvas.restoreState()
    canvas.restoreState()


def _draw_values(canvas, design, context: dict, font: str) -> None:
    """The company values in one centred row, each with a coloured dot (the design's footer columns, titles only)."""
    titles = [plain(column.get('title', ''), context) for column in (design.footer_columns if design else []) if column.get('title')]
    if not titles:
        return
    size, gap = 11, 14
    items = [(title, pdfmetrics.stringWidth(title, font, size)) for title in titles]
    x = (PAGE[0] - (sum(w + 7 + gap for _, w in items) - gap)) / 2
    y = 16 * mm
    for index, (title, text_width) in enumerate(items):
        canvas.setFillColor(HexColor(VALUE_DOTS[index % len(VALUE_DOTS)]))
        canvas.circle(x + 2, y + size * 0.32, 2.4, stroke=0, fill=1)
        canvas.setFillColor(HexColor(INK))
        canvas.setFont(font, size)
        canvas.drawString(x + 7, y, title)
        x += text_width + 7 + gap


class CertificateFrame:
    """The page drawer for a certificate design: it plays the part PageFrame plays for a letter."""

    def __init__(self, design, context: dict, logo, background=None):
        self.design, self.context, self.logo, self.background = design, context, logo, background
        self.style = clean_style(getattr(design, 'style', None))
        self.accent = design.accent_color if design else '#d81b60'
        self.side = max(design.margin_side_mm if design else 0, 30) * mm
        self.top = 34 * mm
        self.bottom = 52 * mm
        if background is not None:   # the artwork brings its own border, so the wording is kept inside the insets HR chose
            self.side, self.top, self.bottom = (self.style[key] * mm for key in ('inset_side_mm', 'inset_top_mm', 'inset_bottom_mm'))
        self.body_font = register_font(self.style['title_font'], TITLE_FONTS)
        self.is_name_only = background is not None and self.style['name_area'] is not None

    def _draw_name_area(self, canvas, width: float, height: float) -> None:
        """Hide the sample name printed in the artwork and print the employee's name in its place."""
        box = self.style['name_area']
        canvas.setFillColor(HexColor(box['colour'] or _surrounding_colour(self.background, box)))
        pad_x, pad_y = 0.004, 0.008   # a little extra all round, so the edge of the old name is never left showing
        left, top = max(box['x'] - pad_x, 0), max(box['y'] - pad_y, 0)
        right, bottom = min(box['x'] + box['w'] + pad_x, 1), min(box['y'] + box['h'] + pad_y, 1)
        canvas.rect(left * width, height - bottom * height, (right - left) * width, (bottom - top) * height, stroke=0, fill=1)
        font = register_font(self.style['script_font'], SCRIPT_FONTS)
        draw_name(canvas, box, self.context.get('employee_name', ''), font, self.accent, width, height)

    def _draw_covers(self, canvas, width: float, height: float) -> None:
        """Fill each cover box so text already printed in the artwork is hidden (the wording blocks print on top afterwards)."""
        for box in self.style['covers']:
            canvas.setFillColor(HexColor(box['colour'] or _surrounding_colour(self.background, box)))
            canvas.rect(box['x'] * width, height - (box['y'] + box['h']) * height, box['w'] * width, box['h'] * height, stroke=0, fill=1)

    def draw(self, canvas, doc) -> None:
        width, height = PAGE
        if self.background is not None:
            canvas.drawImage(self.background, 0, 0, width=width, height=height, preserveAspectRatio=False)
            self._draw_covers(canvas, width, height)
            if self.style['name_area']:   # the artwork is used as it is: only the name is replaced
                canvas.saveState()
                self._draw_name_area(canvas, width, height)
                canvas.restoreState()
            return
        _, stops, seal = FRAME_COLOURS[self.style['frame']]
        _draw_frame(canvas, stops)
        if self.logo:
            canvas.drawImage(self.logo, 17 * mm, height - 40 * mm, width=36 * mm, height=26 * mm, preserveAspectRatio=True, anchor='nw', mask='auto')
        if self.style['show_seal']:
            _draw_seal(canvas, width / 2, 50 * mm, 14 * mm, *seal)
        if self.style['show_values']:
            _draw_values(canvas, self.design, self.context, register_font(self.style['values_font'], VALUES_FONTS))
