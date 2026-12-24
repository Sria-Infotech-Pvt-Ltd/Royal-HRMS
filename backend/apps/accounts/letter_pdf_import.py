"""Turning a PDF you like into a reusable page design: draw its first page as a picture, and cut the banner and footer out of it.

PDFs come from outside, so every limit here is deliberate: a size cap, only the first page is ever opened, the picture is capped in pixels,
and any file the PDF engine cannot read is refused with a plain message.
"""
import logging
from io import BytesIO

from PIL import Image

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 5 * 1024 * 1024
PREVIEW_WIDTH_PX = 900
CUT_WIDTH_PX = 2000
BACKGROUND_WIDTH_PX = 2480   # an A4 landscape certificate at about 210 dpi
MIN_BOX = 0.02
A4_WIDTH_MM = 210


class PdfImportError(ValueError):
    """The file or the chosen area is not usable; the message is safe to show to the person."""


def _open_first_page(pdf_bytes: bytes):
    if not pdf_bytes.startswith(b'%PDF'):
        raise PdfImportError('This is not a PDF file.')
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise PdfImportError('The PDF must be 5 MB or smaller.')
    try:
        import pypdfium2 as pdfium
        document = pdfium.PdfDocument(pdf_bytes)
        if len(document) == 0:
            raise PdfImportError('This PDF has no pages.')
        return document, document[0]
    except PdfImportError:
        raise
    except Exception as exc:  # noqa: BLE001 - a damaged, encrypted or unusual PDF must not become a server error
        logger.warning('A PDF could not be opened for page design import: %s', exc)
        raise PdfImportError('This PDF could not be read. It may be damaged or password protected.') from exc


def _render(pdf_bytes: bytes, width_px: int) -> tuple[Image.Image, int]:
    document, page = _open_first_page(pdf_bytes)
    try:
        page_width_pt = page.get_width() or 595
        image = page.render(scale=min(4.0, width_px / page_width_pt)).to_pil().convert('RGB')
        return image, len(document)
    finally:
        document.close()


def _png(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


def dominant_colours(image: Image.Image, count: int = 6) -> list[str]:
    """The main colours of the page as #rrggbb, most common first, with near-white and near-grey skipped so real brand colours show."""
    small = image.resize((120, int(120 * image.height / max(1, image.width)) or 1))
    palette = small.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
    raw = palette.getpalette() or []
    counts = sorted(palette.getcolors() or [], reverse=True)
    result: list[str] = []
    for _n, index in counts:
        r, g, b = raw[index * 3:index * 3 + 3]
        if min(r, g, b) > 235 or (max(r, g, b) - min(r, g, b) < 18):
            continue
        result.append(f'#{r:02x}{g:02x}{b:02x}')
        if len(result) == count:
            break
    return result


def page_as_background(pdf_bytes: bytes) -> bytes:
    """The first page as a full-page picture (PNG) for a certificate's artwork. Only a landscape page is accepted."""
    image, _pages = _render(pdf_bytes, BACKGROUND_WIDTH_PX)
    if image.height >= image.width:
        raise PdfImportError('Use a landscape certificate (wider than it is tall).')
    return _png(image)


def preview_first_page(pdf_bytes: bytes) -> dict:
    """{png, width, height, page_count, colours} of the first page, for the cropping screen."""
    image, pages = _render(pdf_bytes, PREVIEW_WIDTH_PX)
    return {'png': _png(image), 'width': image.width, 'height': image.height, 'page_count': pages, 'colours': dominant_colours(image)}


def _check_box(box) -> tuple[float, float, float, float]:
    try:
        x, y, w, h = (float(box[key]) for key in ('x', 'y', 'w', 'h'))
    except (TypeError, ValueError, KeyError) as exc:
        raise PdfImportError('The chosen area is not valid.') from exc
    if not (0 <= x <= 1 and 0 <= y <= 1) or w < MIN_BOX or h < MIN_BOX or x + w > 1.0001 or y + h > 1.0001:
        raise PdfImportError('The chosen area must be inside the page and not tiny.')
    return x, y, w, h


def cut_areas(pdf_bytes: bytes, boxes: dict) -> dict[str, dict]:
    """For each named box (fractions of the page: x, y, w, h) -> {png, height_mm}: a sharp PNG of that area and the height it takes
    when printed across the full A4 width (which is how the page design draws it)."""
    image, _pages = _render(pdf_bytes, CUT_WIDTH_PX)
    cuts = {}
    for name, box in boxes.items():
        x, y, w, h = _check_box(box)
        crop = image.crop((round(x * image.width), round(y * image.height), round((x + w) * image.width), round((y + h) * image.height)))
        cuts[name] = {'png': _png(crop), 'height_mm': A4_WIDTH_MM * crop.height / max(1, crop.width)}
    return cuts
