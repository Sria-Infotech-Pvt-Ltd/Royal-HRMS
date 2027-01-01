"""
Reads the text of an uploaded PDF, JPG or PNG on our own server. The document is never sent to an outside service, never written to
disk here, and its text is never logged.

A PDF with real text is read directly. A scan or a photo needs the text reader (RapidOCR), which is an optional install
(requirements-document-reading.txt): without it, only PDFs with real text can be read, and the caller is told so.
"""
from __future__ import annotations

import importlib.util
import io
import logging
import threading

logger = logging.getLogger(__name__)

MAX_PAGES = 3             # an identity document or a cancelled cheque is one or two pages
MAX_SIDE_PIXELS = 1800    # enough for the small print of a card; larger photos only take longer
MAX_PIXELS = 60_000_000   # a small file can unpack into a huge picture
_PDF_SCALE = 2.5
_MIN_CONFIDENCE = 0.5
_MIN_TEXT_LENGTH = 20     # less than this in a PDF is a page number or a stamp, not the document
_THREADS = 2

_reader = None
_lock = threading.Lock()


class UnreadableDocument(Exception):
    """The file cannot be read; the message can be shown."""


def can_read_pictures() -> bool:
    return all(importlib.util.find_spec(name) is not None for name in ('rapidocr', 'onnxruntime'))


def _load_reader():
    """The text reader, loaded once per process with the model files that come with the package (nothing is downloaded)."""
    global _reader
    if _reader is None:
        from rapidocr import RapidOCR
        _reader = RapidOCR(params={
            'Global.log_level': 'error', 'EngineConfig.onnxruntime.intra_op_num_threads': _THREADS,
            'EngineConfig.onnxruntime.inter_op_num_threads': 1,
        })
    return _reader


def _picture_lines(picture) -> list[str]:
    """The lines of text in a PIL picture, from top to bottom. One at a time: the reader is not safe to share between threads."""
    import numpy
    from PIL import ImageOps

    picture = ImageOps.exif_transpose(picture).convert('RGB')
    picture.thumbnail((MAX_SIDE_PIXELS, MAX_SIDE_PIXELS))
    with _lock:
        found = _load_reader()(numpy.asarray(picture)[:, :, ::-1])
    if not found.txts:
        return []
    return [text.strip() for text, score in zip(found.txts, found.scores) if score >= _MIN_CONFIDENCE and text.strip()]


def _open_picture(data: bytes):
    from PIL import Image

    try:
        picture = Image.open(io.BytesIO(data))
        if picture.width * picture.height > MAX_PIXELS:
            raise UnreadableDocument('This picture is too large to read. Upload a smaller one.')
        picture.load()
        return picture
    except (OSError, Image.DecompressionBombError) as exc:
        raise UnreadableDocument('This picture could not be opened. Upload it again as JPG, PNG or PDF.') from exc


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        return '\n'.join((page.extract_text() or '') for page in PdfReader(io.BytesIO(data)).pages[:MAX_PAGES])
    except Exception as exc:  # noqa: BLE001 - pypdf raises many kinds of errors for a damaged or locked file
        logger.info('A PDF could not be read as text: %s', type(exc).__name__)
        raise UnreadableDocument('Could not read this PDF. It may be damaged or protected by a password.') from exc


def _pdf_pictures(data: bytes) -> list:
    import pypdfium2

    document = pypdfium2.PdfDocument(data)
    try:
        pictures = []
        for index in range(min(len(document), MAX_PAGES)):
            page = document[index]
            width, height = page.get_size()
            scale = min(_PDF_SCALE, MAX_SIDE_PIXELS / max(width, height, 1))
            pictures.append(page.render(scale=scale).to_pil())
        return pictures
    finally:
        document.close()


def read_lines(data: bytes, content_type: str) -> list[str]:
    """The document's text, one entry per line. Raises UnreadableDocument with a message for the person."""
    is_pdf = content_type == 'application/pdf'
    if is_pdf:
        text = _pdf_text(data)
        if len(text.strip()) >= _MIN_TEXT_LENGTH:
            return [line.strip() for line in text.splitlines() if line.strip()]
    if not can_read_pictures():
        raise UnreadableDocument('Reading photos and scans is not installed on this server yet. Type the details, or upload a PDF with real text.')
    pictures = _pdf_pictures(data) if is_pdf else [_open_picture(data)]
    return [line for picture in pictures for line in _picture_lines(picture)]
