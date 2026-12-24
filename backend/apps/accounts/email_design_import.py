"""Turning an image, PDF or Word file you like into pieces of an email design: brand colours, a banner and a footer picture.

The file comes from outside, so every limit here is deliberate: a size cap, a pixel cap, only the first page of a PDF, a cap on what a Word
file may unpack to, and any file that cannot be read is refused with a plain message. Images and PDFs are cropped from the page (the banner
is the top share, the footer the bottom share); a Word file has no fixed page here, so its embedded pictures are offered to choose from.
"""
import logging
import re
import zipfile
from collections import Counter
from io import BytesIO

from PIL import Image, UnidentifiedImageError

from apps.accounts.letter_pdf_import import (
    CUT_WIDTH_PX, MAX_PDF_BYTES, PREVIEW_WIDTH_PX, PdfImportError, _check_box, _png, _render, dominant_colours,
)

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = MAX_PDF_BYTES
MAX_PIXELS = 40_000_000
MAX_DOCX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_DOCX_PICTURES = 24
THUMB_WIDTH_PX = 520
PICTURE_SUFFIXES = ('.png', '.jpg', '.jpeg')
HEX_VALUE = re.compile(r'srgbClr val="([0-9A-Fa-f]{6})"')


# The same refusal the PDF importer raises, so one `except` covers the shared cropping code too.
DesignImportError = PdfImportError


def detect_kind(data: bytes) -> str:
    """'pdf', 'image' or 'docx' from the file's own first bytes (the name and declared type are never trusted)."""
    if len(data) > MAX_FILE_BYTES:
        raise DesignImportError('The file must be 5 MB or smaller.')
    if data.startswith(b'%PDF'):
        return 'pdf'
    if data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8\xff'):
        return 'image'
    if data.startswith(b'PK'):
        return 'docx'
    raise DesignImportError('Use a PNG or JPEG picture, a PDF, or a Word (.docx) file.')


def _open_picture(data: bytes) -> Image.Image:
    try:
        probe = Image.open(BytesIO(data))
        if probe.width * probe.height > MAX_PIXELS:
            raise DesignImportError('This picture is too large. Use one under 40 megapixels.')
        probe.load()
    except DesignImportError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        logger.warning('A picture could not be opened for email design import: %s', exc)
        raise DesignImportError('This picture could not be read.') from exc
    if probe.mode in ('RGBA', 'LA', 'P'):
        flat = Image.new('RGB', probe.size, (255, 255, 255))   # transparent areas become white, as a mail client would show them
        flat.paste(probe.convert('RGBA'), mask=probe.convert('RGBA').split()[-1])
        return flat
    return probe.convert('RGB')


def _scaled(image: Image.Image, width_px: int) -> Image.Image:
    if image.width <= width_px:
        return image
    return image.resize((width_px, max(1, round(image.height * width_px / image.width))), Image.Resampling.LANCZOS)


def _page(data: bytes, kind: str, width_px: int) -> Image.Image:
    if kind == 'pdf':
        return _render(data, width_px)[0]
    return _scaled(_open_picture(data), width_px)


def _docx_zip(data: bytes) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise DesignImportError('This Word file could not be read.') from exc
    names = archive.namelist()
    if 'word/document.xml' not in names:
        raise DesignImportError('This is not a Word (.docx) file.')
    if sum(item.file_size for item in archive.infolist()) > MAX_DOCX_UNPACKED_BYTES:
        raise DesignImportError('This Word file is too large to read.')
    return archive


def _docx_colours(archive: zipfile.ZipFile) -> list[str]:
    counts: Counter = Counter()
    for name in archive.namelist():
        if name.startswith('word/') and name.endswith('.xml') and archive.getinfo(name).file_size < 5_000_000:
            counts.update(value.lower() for value in HEX_VALUE.findall(archive.read(name).decode('utf-8', 'ignore')))
    result = []
    for value, _n in counts.most_common():
        r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
        if min(r, g, b) > 235 or max(r, g, b) - min(r, g, b) < 18:
            continue   # white, black and grey are not brand colours
        result.append(f'#{value}')
        if len(result) == 6:
            break
    return result


def _docx_pictures(archive: zipfile.ZipFile) -> list[Image.Image]:
    pictures = []
    for name in sorted(archive.namelist()):
        if not (name.startswith('word/media/') and name.lower().endswith(PICTURE_SUFFIXES)):
            continue
        if archive.getinfo(name).file_size > MAX_FILE_BYTES:
            continue
        try:
            pictures.append(_open_picture(archive.read(name)))
        except DesignImportError:
            continue   # a picture format we cannot read (or a huge one) is simply not offered
        if len(pictures) == MAX_DOCX_PICTURES:
            break
    return pictures


def preview(data: bytes) -> dict:
    """What the screen needs to let the person mark the pieces: for an image or PDF, the page as a PNG; for a Word file, its pictures."""
    kind = detect_kind(data)
    if kind == 'docx':
        archive = _docx_zip(data)
        pictures = _docx_pictures(archive)
        if not pictures:
            raise DesignImportError('This Word file has no pictures to use. Add the logo or banner to it, or upload a PDF instead.')
        return {'kind': kind, 'colours': _docx_colours(archive),
                'pictures': [{'index': i, 'png': _png(_scaled(p, THUMB_WIDTH_PX)), 'width': p.width, 'height': p.height}
                             for i, p in enumerate(pictures)]}
    image = _page(data, kind, PREVIEW_WIDTH_PX)
    return {'kind': kind, 'png': _png(image), 'width': image.width, 'height': image.height, 'colours': dominant_colours(image)}


def pieces(data: bytes, boxes: dict | None = None, picture_indexes: dict | None = None) -> dict[str, bytes]:
    """{'banner': png, 'footer': png} for the pieces asked for. `boxes` are page fractions {x, y, w, h} (image or PDF);
    `picture_indexes` say which embedded picture of a Word file is the banner and which the footer."""
    kind = detect_kind(data)
    cuts: dict[str, bytes] = {}
    if kind == 'docx':
        pictures = _docx_pictures(_docx_zip(data))
        for name, index in (picture_indexes or {}).items():
            if not isinstance(index, int) or not 0 <= index < len(pictures):
                raise DesignImportError('The chosen picture is not in the file.')
            cuts[name] = _png(_scaled(pictures[index], CUT_WIDTH_PX))
        return cuts
    image = _page(data, kind, CUT_WIDTH_PX)
    for name, box in (boxes or {}).items():
        x, y, w, h = _check_box(box)
        crop = image.crop((round(x * image.width), round(y * image.height), round((x + w) * image.width), round((y + h) * image.height)))
        cuts[name] = _png(crop)
    return cuts
