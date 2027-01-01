"""The company's logo on the payslip and Form 16 PDFs.

Both statements are the COMPANY's documents (the employer's name leads, AIRA is named underneath as the software), so the header also
carries the logo uploaded in Settings > Company Info. On Form 16 the logo sits on a small white badge, so a dark or transparent logo stays
readable on its dark header band; the payslip has a white header and places the logo itself (read_company_logo). It is optional by design:
a missing file, an unreadable image or an unsupported format (an SVG, say) simply leaves the logo out, and the statement is produced
exactly as before. A PDF must never fail because of a logo.

For the payslip the logo's fully transparent margin is cropped off losslessly (read_payslip_logo), so the mark itself fills the space
it is given, and its own main colours become the payslip's brand accent bar (logo_accent_colours). The artwork is never redrawn,
recoloured or stretched.
"""
from __future__ import annotations

import colorsys
import logging
import math
import statistics
from functools import lru_cache
from io import BytesIO

import requests
from django.core.cache import cache
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader

logger = logging.getLogger(__name__)

# The badge the logo is fitted into (inside a 1.5 mm white margin), and the gap between the badge and the company name next to it.
BADGE_HEIGHT = 17 * mm
BADGE_MAX_WIDTH = 34 * mm
BADGE_PADDING = 1.5 * mm
GAP_AFTER_BADGE = 4 * mm
MAX_LOGO_BYTES = 5 * 1024 * 1024   # same ceiling as every other upload in the app
LOGO_FETCH_TIMEOUT_SECONDS = 5
# When the picture store does not answer, the next PDFs do without the logo for a minute: a dispatch must not wait again for each payslip.
LOGO_UNREACHABLE_KEY, LOGO_UNREACHABLE_SECONDS = 'pdf-company-logo-unreachable', 60
ALPHA_VISIBLE = 0                   # trimming crops only fully transparent pixels: no part of the artwork, however faint, is removed
MIN_VIVID_PIXELS = 200              # fewer clearly coloured pixels than this on the thumbnail: no brand colours


@lru_cache(maxsize=2)
def _fetched_logo(url: str) -> bytes:
    """The logo from its own address, kept while this process runs: every uploaded logo gets a new address."""
    response = requests.get(url, timeout=LOGO_FETCH_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.content


def _logo_bytes(logo) -> bytes:
    """The file's bytes. The picture store in use (ImageKitStorage) cannot be read as a file, only through the picture's address."""
    try:
        with logo.open('rb') as handle:
            return handle.read(MAX_LOGO_BYTES + 1)
    except NotImplementedError:
        if cache.get(LOGO_UNREACHABLE_KEY):
            return b''
        try:
            return _fetched_logo(logo.url)
        except requests.RequestException:
            cache.set(LOGO_UNREACHABLE_KEY, True, LOGO_UNREACHABLE_SECONDS)
            raise


def read_company_logo(company) -> tuple[bytes, ImageReader] | None:
    """The company's uploaded logo (Settings > Company Info): its bytes and a reader that has already decoded it. None when there is
    no logo or it cannot be used (missing file, over 5 MB, not an image reportlab can decode, such as an SVG)."""
    logo = getattr(company, 'logo', None)
    if not logo:
        return None
    try:
        data = _logo_bytes(logo)
        if not data or len(data) > MAX_LOGO_BYTES:
            return None
        reader = ImageReader(BytesIO(data))
        reader.getSize()   # raises for a file reportlab cannot decode (an SVG, a corrupt image ...)
        return data, reader
    except Exception:   # noqa: BLE001 - any storage or image problem means "no logo", never a failed PDF
        logger.warning('The company logo could not be added to a PDF; leaving it out.', exc_info=True)
        return None


@lru_cache(maxsize=2)
def trim_transparent_padding(data: bytes) -> bytes:
    """The logo with its fully transparent outer margin cropped off, re-saved as a lossless PNG (colours, transparency and
    proportions of the artwork itself untouched), so the mark fills the space the payslip gives it. The same bytes when the
    image has no transparency or no margin to crop. Cached: a dispatch renders one payslip after another with the same logo."""
    with Image.open(BytesIO(data)) as image:
        has_alpha = image.mode in ('RGBA', 'LA') or (image.mode == 'P' and 'transparency' in image.info)
        if not has_alpha:
            return data
        rgba = image.convert('RGBA')
    box = rgba.getchannel('A').point(lambda alpha: 255 if alpha > ALPHA_VISIBLE else 0).getbbox()
    if box is None or box == (0, 0, *rgba.size):
        return data
    buffer = BytesIO()
    # Fast, lossless: reportlab decodes the image and compresses it into the PDF itself, so a smaller PNG here gains nothing.
    rgba.crop(box).save(buffer, format='PNG', compress_level=1)
    return buffer.getvalue()


def read_payslip_logo(company) -> tuple[bytes, ImageReader] | None:
    """read_company_logo(), with the transparent margin trimmed (the payslip places the logo itself, without a badge). An
    image that cannot be trimmed is used as uploaded."""
    logo = read_company_logo(company)
    if logo is None:
        return None
    try:
        trimmed = trim_transparent_padding(logo[0])
    except Exception:   # noqa: BLE001 - a logo that cannot be trimmed is still a usable logo
        logger.warning('The company logo could not be trimmed; using it as uploaded.', exc_info=True)
        return logo
    return logo if trimmed == logo[0] else (trimmed, ImageReader(BytesIO(trimmed)))


def _vivid_pixels(data: bytes) -> list:
    """(hue in degrees, x, y, (r, g, b), vividness) for the logo's opaque, clearly coloured pixels, on a small thumbnail."""
    with Image.open(BytesIO(data)) as image:
        image.thumbnail((160, 160))   # shrink first: a palette image keeps its exact colours (nearest-neighbour)
        thumbnail = image.convert('RGBA')
    pixels = []
    for index, (red, green, blue, alpha) in enumerate(thumbnail.getdata()):
        if alpha < 200:
            continue
        hue, saturation, value = colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)
        if saturation >= 0.5 and value >= 0.4:
            x, y = index % thumbnail.width, index // thumbnail.width
            pixels.append((hue * 360, x, y, (red, green, blue), saturation * value))
    return pixels


def _hue_distance(first: float, second: float) -> float:
    return min(abs(first - second), 360 - abs(first - second))


def _hue_peaks(pixels: list) -> list:
    """Centre hues (degrees) of the logo's main colours: the busiest 10-degree hue bands, at least 40 degrees apart, each holding
    at least 8% of the coloured pixels. At most four."""
    counts = [0] * 36
    for pixel in pixels:
        counts[int(pixel[0] // 10) % 36] += 1
    smoothed = [counts[band - 1] + counts[band] + counts[(band + 1) % 36] for band in range(36)]
    peaks = []
    for band in sorted(range(36), key=lambda band: -smoothed[band]):
        if smoothed[band] < 0.08 * len(pixels) or len(peaks) == 4:
            break
        if all(_hue_distance(band * 10, peak * 10) >= 40 for peak in peaks):
            peaks.append(band)
    return [band * 10 + 5 for band in peaks]


@lru_cache(maxsize=2)
def logo_accent_colours(data: bytes) -> tuple[str, ...]:
    """The logo's own main colours as '#RRGGBB', for the payslip's brand accent bar: up to four, in the order they sit around
    the mark clockwise from its left side (a four-colour mark reads left, top, right, bottom). Empty when the logo has fewer
    than two clear colours (a one-colour or greyscale logo) or cannot be read; the payslip then uses its neutral accent."""
    try:
        pixels = _vivid_pixels(data)
    except Exception:   # noqa: BLE001 - no accent colours is a valid answer; the PDF never fails over a logo
        logger.warning('The company logo colours could not be read; using the neutral accent.', exc_info=True)
        return ()
    if len(pixels) < MIN_VIVID_PIXELS:
        return ()
    centre_x = sum(pixel[1] for pixel in pixels) / len(pixels)
    centre_y = sum(pixel[2] for pixel in pixels) / len(pixels)
    found = []
    for hue in _hue_peaks(pixels):
        members = [pixel for pixel in pixels if _hue_distance(pixel[0], hue) <= 20]
        middle = statistics.median(pixel[4] for pixel in members)
        vivid = [pixel[3] for pixel in members if pixel[4] >= middle]   # the brighter half: a gradient's lively end
        colour = '#' + ''.join(f'{int(statistics.median(rgb[channel] for rgb in vivid)):02X}' for channel in range(3))
        x = sum(pixel[1] for pixel in members) / len(members) - centre_x
        y = centre_y - sum(pixel[2] for pixel in members) / len(members)
        # Clockwise, starting at half past seven: a colour level with the centre on the left (180 degrees) comes first even
        # when it sits a little below the centre.
        found.append(((225 - math.degrees(math.atan2(y, x))) % 360, colour))
    return tuple(colour for _, colour in sorted(found)) if len(found) >= 2 else ()


def _logo_reader(company) -> ImageReader | None:
    """The company's uploaded logo as something reportlab can draw, or None when there is none or it cannot be read."""
    logo = read_company_logo(company)
    return logo[1] if logo else None


TITLE_FONT = 'Helvetica-Bold'
TITLE_SIZE = 17
TITLE_MIN_SIZE = 9


def draw_company_title(c, name: str, left: float, baseline: float, right_limit: float) -> float:
    """Writes the company's name as the statement's title, shrinking the letters (down to a minimum) and then cutting it with an ellipsis so it
    never runs into the title on the right (`right_limit` is where the name must end). Returns the font size used."""
    size = TITLE_SIZE
    text = name.strip()
    while size > TITLE_MIN_SIZE and c.stringWidth(text, TITLE_FONT, size) > right_limit - left:
        size -= 0.5
    if c.stringWidth(text, TITLE_FONT, size) > right_limit - left:
        # Still too wide at the smallest size: cut it and say so with an ellipsis (the full name is in Company Info and the rest of the page).
        while len(text) > 1 and c.stringWidth(text + '...', TITLE_FONT, size) > right_limit - left:
            text = text[:-1].rstrip()
        text += '...'
    c.setFont(TITLE_FONT, size)
    c.drawString(left, baseline, text)
    return size


def draw_company_logo(c, company, left: float, top: float) -> float:
    """Draws the logo on a white badge whose top-left corner is (left, top). Returns the width used, including the gap, so the caller can
    move the company name to the right of it; 0 when there is no logo to draw."""
    reader = _logo_reader(company)
    if reader is None:
        return 0.0
    image_width, image_height = reader.getSize()
    inner_height = BADGE_HEIGHT - 2 * BADGE_PADDING
    inner_width = BADGE_MAX_WIDTH - 2 * BADGE_PADDING
    scale = min(inner_width / image_width, inner_height / image_height)
    drawn_width, drawn_height = image_width * scale, image_height * scale
    badge_width = drawn_width + 2 * BADGE_PADDING

    c.saveState()
    c.setFillColor(colors.white)
    c.roundRect(left, top - BADGE_HEIGHT, badge_width, BADGE_HEIGHT, 2 * mm, fill=1, stroke=0)
    c.drawImage(
        reader, left + BADGE_PADDING, top - BADGE_HEIGHT + (BADGE_HEIGHT - drawn_height) / 2,
        width=drawn_width, height=drawn_height, mask='auto',
    )
    c.restoreState()
    return badge_width + GAP_AFTER_BADGE
