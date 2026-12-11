"""
Upload and link validation for training materials.

Files are checked by their actual content (magic bytes / container
structure), not their name or declared type. External video links are only
ever embedded or opened by the employee's browser — the server never
fetches them, so there is no server-side request to forge (SSRF) — and are
still restricted to https, public host names and known providers.
"""
from __future__ import annotations

import contextlib
import io
import ipaddress
import os
import re
import tempfile
import zipfile
from urllib.parse import parse_qs, urlparse

from django.conf import settings

MB = 1024 * 1024


def _limit(name: str, default_mb: int) -> int:
    return int(getattr(settings, name, default_mb)) * MB


# Browser uploads pass through the Next.js /api proxy, which forwards at most
# 10 MB of a request body (next.config proxyClientMaxBodySize) — the defaults
# stay under it. Larger files need that limit and nginx client_max_body_size
# raised first, then these settings. Long videos: use a YouTube / Vimeo link.
DOC_MAX_BYTES = _limit('TRAINING_DOCUMENT_MAX_MB', 9)
VIDEO_MAX_BYTES = _limit('TRAINING_VIDEO_MAX_MB', 9)
THUMB_MAX_BYTES = _limit('TRAINING_THUMBNAIL_MAX_MB', 2)

DOCUMENT_FORMATS = {
    '.pdf': 'pdf',
    '.pptx': 'pptx',
    '.docx': 'docx',
}
VIDEO_FORMATS = {
    '.mp4': 'mp4',
    '.m4v': 'mp4',
    '.webm': 'webm',
}
CONTENT_TYPES = {
    'pdf': 'application/pdf',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'mp4': 'video/mp4',
    'webm': 'video/webm',
    'png': 'image/png',
    'jpeg': 'image/jpeg',
}
_OOXML_MAIN = {'pptx': 'ppt/', 'docx': 'word/'}


class TrainingValidationError(Exception):
    def __init__(self, message: str, field: str = ''):
        super().__init__(message)
        self.field = field


def _ext(upload) -> str:
    return os.path.splitext(getattr(upload, 'name', '') or '')[1].lower()


def _size(upload, max_bytes: int, label: str, field: str) -> None:
    size = getattr(upload, 'size', None) or 0
    if size <= 0:
        raise TrainingValidationError(f'The {label} is empty.', field)
    if size > max_bytes:
        raise TrainingValidationError(f'The {label} must be {max_bytes // MB} MB or smaller.', field)


def _head(upload, n: int = 4096) -> bytes:
    upload.seek(0)
    data = upload.read(n)
    upload.seek(0)
    return data


def detect_document_format(upload) -> str | None:
    head = _head(upload, 8)
    if head.startswith(b'%PDF-'):
        return 'pdf'
    if head.startswith(b'PK\x03\x04'):
        try:
            upload.seek(0)
            with zipfile.ZipFile(upload) as zf:
                names = zf.namelist()
        except zipfile.BadZipFile:
            return None
        finally:
            upload.seek(0)
        if '[Content_Types].xml' not in names:
            return None
        for fmt, folder in _OOXML_MAIN.items():
            if any(n.startswith(folder) for n in names):
                return fmt
    return None


def validate_document(upload) -> str:
    """PDF, PowerPoint (.pptx) or Word (.docx); returns the format."""
    if upload is None:
        raise TrainingValidationError('Choose a file to upload.', 'file')
    _size(upload, DOC_MAX_BYTES, 'document', 'file')
    expected = DOCUMENT_FORMATS.get(_ext(upload))
    if expected is None:
        raise TrainingValidationError('Upload a PDF, PowerPoint (.pptx) or Word (.docx) file.', 'file')
    actual = detect_document_format(upload)
    if actual != expected:
        raise TrainingValidationError('The file content does not match its type, or the file is damaged.', 'file')
    if actual == 'pdf':
        upload.seek(max(0, upload.size - 2048))
        tail = upload.read()
        upload.seek(0)
        if b'%%EOF' not in tail:
            raise TrainingValidationError('The PDF file is incomplete or damaged.', 'file')
    return actual


def detect_video_format(head: bytes) -> str | None:
    if len(head) >= 12 and head[4:8] == b'ftyp':
        return 'mp4'
    if head.startswith(b'\x1a\x45\xdf\xa3'):
        return 'webm'
    return None


def validate_video(upload) -> str:
    """MP4 or WebM; returns the format."""
    if upload is None:
        raise TrainingValidationError('Choose a video to upload.', 'file')
    _size(upload, VIDEO_MAX_BYTES, 'video', 'file')
    expected = VIDEO_FORMATS.get(_ext(upload))
    if expected is None:
        raise TrainingValidationError('Upload an MP4 or WebM video.', 'file')
    if detect_video_format(_head(upload, 16)) != expected:
        raise TrainingValidationError('The file is not a valid MP4 / WebM video.', 'file')
    return expected


def minio_video_max_bytes() -> int:
    from apps.training.storage import minio_video_max_mb
    return minio_video_max_mb() * MB


MP4_INDEX_MAX_BYTES = 32 * MB          # the moov index of a long video is a few MB at most
_H264 = {b'avc1', b'avc3'}
_AAC = {b'mp4a'}
_OTHER_VIDEO = {b'hvc1', b'hev1', b'av01', b'vp08', b'vp09', b'mp4v', b'dvh1', b'dvhe'}
_OTHER_AUDIO = {b'ac-3', b'ec-3', b'Opus', b'fLaC', b'alac', b'.mp3', b'samr', b'sowt', b'twos', b'lpcm'}
NOT_STREAMABLE = ('This MP4 can\'t be prepared for streaming automatically. Re-export it with "Fast start" / '
                  '"Optimize for web" turned on (e.g. HandBrake "Web Optimized"), then upload it again.')
DAMAGED_MP4 = 'The MP4 file is incomplete or damaged.'
_MAX_TOP_BOXES = 10_000
_COPY_CHUNK = MB                       # bytes copied at a time while relocating the index
_OFFSET_PATH = {b'moov', b'trak', b'mdia', b'minf', b'stbl'}   # containers on the way to stco / co64


def _mp4_top_boxes(upload):
    """Yield (type, offset, size) for the top-level MP4 boxes, reading headers only."""
    total = upload.size
    pos = 0
    while pos + 8 <= total:
        upload.seek(pos)
        hdr = upload.read(16)
        if len(hdr) < 8:
            return
        size, kind = int.from_bytes(hdr[:4], 'big'), hdr[4:8]
        if size == 1:
            if len(hdr) < 16:
                return
            size = int.from_bytes(hdr[8:16], 'big')
        elif size == 0:
            size = total - pos
        if size < 8:
            return
        yield kind, pos, size
        pos += size


class Mp4Layout:
    """Result of validate_minio_video: whether the index already comes first and, if not, the
    rewritten index to put in front of the media data (see faststart_file)."""

    def __init__(self, moov: tuple[int, int], first_media: int | None, patched_moov: bytes | None = None):
        self.moov, self.first_media, self.patched_moov = moov, first_media, patched_moov

    @property
    def faststart(self) -> bool:
        return self.patched_moov is None


def _child_boxes(buf, start: int, end: int):
    """(type, box start, payload start, box end) of the boxes inside buf[start:end]."""
    pos = start
    while pos + 8 <= end:
        size, kind, payload = int.from_bytes(buf[pos:pos + 4], 'big'), bytes(buf[pos + 4:pos + 8]), pos + 8
        if size == 1:
            if pos + 16 > end:
                raise ValueError('short box header')
            size, payload = int.from_bytes(buf[pos + 8:pos + 16], 'big'), pos + 16
        elif size == 0:
            size = end - pos
        if size < payload - pos or pos + size > end:
            raise ValueError('box outside its parent')
        yield kind, pos, payload, pos + size
        pos += size


def _shift_chunk_offsets(moov: bytes, shift) -> bytes:
    """A copy of the moov box with every stco / co64 chunk offset passed through shift(offset).
    Only those tables change; ValueError when the index can't be rewritten safely."""
    buf = bytearray(moov)
    tables = 0

    def walk(start, end):
        nonlocal tables
        for kind, _box_start, payload, box_end in _child_boxes(buf, start, end):
            if kind in _OFFSET_PATH:
                walk(payload, box_end)
            elif kind == b'saio':
                raise ValueError('auxiliary offsets (encrypted content) are not supported')
            elif kind in (b'stco', b'co64'):
                width = 4 if kind == b'stco' else 8
                count = int.from_bytes(buf[payload + 4:payload + 8], 'big')
                first = payload + 8
                if first + count * width > box_end:
                    raise ValueError('chunk offset table outside its box')
                for at in range(first, first + count * width, width):
                    new = shift(int.from_bytes(buf[at:at + width], 'big'))
                    if new >= 1 << (8 * width):
                        raise ValueError('chunk offset too large for its table')
                    buf[at:at + width] = new.to_bytes(width, 'big')
                tables += 1

    _kind, _start, payload, end = next(_child_boxes(buf, 0, len(buf)))
    walk(payload, end)
    if not tables:
        raise ValueError('no chunk offset table')
    return bytes(buf)


def validate_minio_video(upload) -> Mp4Layout:
    """MP4 with H.264 video (and AAC audio, if any). Only box headers and the index are read —
    never the whole video. When the index is at the end of the file (common for screen recorders
    and phones), the rewritten index is prepared here and faststart_file() moves it to the front
    without re-encoding, so the video streams and seeks over HTTP range requests."""
    if upload is None:
        raise TrainingValidationError('Choose a video to upload.', 'file')
    _size(upload, minio_video_max_bytes(), 'video', 'file')
    if _ext(upload) not in ('.mp4', '.m4v'):
        raise TrainingValidationError('Upload an MP4 video (H.264 video with AAC audio).', 'file')
    if detect_video_format(_head(upload, 16)) != 'mp4':
        raise TrainingValidationError('The file is not a valid MP4 video.', 'file')
    try:
        boxes = []
        for box in _mp4_top_boxes(upload):
            boxes.append(box)
            if len(boxes) > _MAX_TOP_BOXES:
                raise TrainingValidationError(DAMAGED_MP4, 'file')
    finally:
        upload.seek(0)
    kinds = [k for k, _o, _s in boxes]
    if not boxes or boxes[-1][1] + boxes[-1][2] > upload.size or kinds.count(b'moov') != 1:
        raise TrainingValidationError(DAMAGED_MP4, 'file')
    moov = next((o, s) for k, o, s in boxes if k == b'moov')
    first_media = next((o for k, o, _s in boxes if k in (b'mdat', b'moof')), None)
    if moov[1] > MP4_INDEX_MAX_BYTES:
        raise TrainingValidationError('The MP4 index is unusually large. Re-export the video and try again.', 'file')
    upload.seek(moov[0])
    index = upload.read(moov[1])
    upload.seek(0)
    formats = set()
    at = index.find(b'stsd')
    while at != -1:
        formats.add(index[at + 16:at + 20])        # stsd: version/flags, entry count, entry size, format
        at = index.find(b'stsd', at + 4)
    if formats & _OTHER_VIDEO or not formats & _H264:
        raise TrainingValidationError('The video must use H.264 (AVC) video. Re-export it as MP4 with H.264 video '
                                      'and AAC audio — other codecs (e.g. H.265/HEVC) don\'t play in every browser.',
                                      'file')
    if formats & _OTHER_AUDIO:
        raise TrainingValidationError('The audio must be AAC. Re-export the video as MP4 with H.264 video and AAC '
                                      'audio.', 'file')
    if first_media is None or moov[0] < first_media:
        return Mp4Layout(moov, first_media)                        # already streamable
    if b'moof' in kinds:                                           # fragmented MP4 with a trailing index
        raise TrainingValidationError(NOT_STREAMABLE, 'file')
    # Moving moov (size S) in front of the first media box shifts everything between that box and
    # the old moov position by S; data before it, or after the old moov, keeps its offset.
    insert_at, moov_end, size = first_media, moov[0] + moov[1], moov[1]

    def shift(offset):
        return offset + size if insert_at <= offset < moov[0] else offset

    try:
        patched = _shift_chunk_offsets(index, shift)
    except ValueError:
        raise TrainingValidationError(NOT_STREAMABLE, 'file') from None
    if moov_end > upload.size:
        raise TrainingValidationError(DAMAGED_MP4, 'file')
    return Mp4Layout(moov, first_media, patched)


def _copy(src, start: int, length: int, dst) -> None:
    src.seek(start)
    while length > 0:
        chunk = src.read(min(_COPY_CHUNK, length))
        if not chunk:
            raise OSError('the upload ended early')
        dst.write(chunk)
        length -= len(chunk)


@contextlib.contextmanager
def faststart_file(upload, layout: Mp4Layout):
    """The video to store: the upload itself when already streamable, otherwise a temporary copy
    with the index moved to the front (same bytes, same size, no re-encoding). Copied 1 MB at a
    time; the temporary file is removed when the block ends, also on errors."""
    if layout.faststart:
        upload.seek(0)
        yield upload
        return
    tmp = tempfile.TemporaryFile(dir=getattr(settings, 'FILE_UPLOAD_TEMP_DIR', None) or None)
    try:
        moov_off, moov_size = layout.moov
        _copy(upload, 0, layout.first_media, tmp)                              # ftyp etc.
        tmp.write(layout.patched_moov)
        _copy(upload, layout.first_media, moov_off - layout.first_media, tmp)   # media data
        _copy(upload, moov_off + moov_size, upload.size - moov_off - moov_size, tmp)   # anything after
        tmp.flush()
        tmp.seek(0)
        yield tmp
    finally:
        tmp.close()
        upload.seek(0)


def validate_thumbnail(upload) -> str:
    """PNG or JPEG image, checked by decoding it; returns 'png' or 'jpeg'."""
    if upload is None:
        raise TrainingValidationError('Choose an image.', 'thumbnail')
    _size(upload, THUMB_MAX_BYTES, 'thumbnail', 'thumbnail')
    expected = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG'}.get(_ext(upload))
    if expected is None:
        raise TrainingValidationError('Upload a PNG or JPG image.', 'thumbnail')
    upload.seek(0)
    data = upload.read()
    upload.seek(0)
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            if img.format != expected:
                raise ValueError
            img.verify()
    except Exception:
        raise TrainingValidationError('The image is damaged or not a real PNG / JPG.', 'thumbnail') from None
    return expected.lower()


# ── External video links ──────────────────────────────────────────────────────

_YT_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
_YT_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtube-nocookie.com', 'www.youtube-nocookie.com'}
_VIMEO_HOSTS = {'vimeo.com', 'www.vimeo.com', 'player.vimeo.com'}
_DIRECT_EXTS = ('.mp4', '.webm', '.m4v')


def _public_host(host: str) -> bool:
    host = (host or '').lower().rstrip('.')
    if not host or host == 'localhost' or host.endswith(('.localhost', '.local', '.internal', '.lan')):
        return False
    try:
        ip = ipaddress.ip_address(host.strip('[]'))
    except ValueError:
        return '.' in host                      # a real domain name
    return ip.is_global                         # literal IPs only when public


def parse_external_video(url: str) -> dict:
    """{'url', 'provider', 'embed_id'} for a supported public video link, else TrainingValidationError."""
    url = (url or '').strip()
    if not url:
        raise TrainingValidationError('Paste the video link.', 'external_url')
    if len(url) > 1000:
        raise TrainingValidationError('The link is too long.', 'external_url')
    parsed = urlparse(url)
    if parsed.scheme != 'https':
        raise TrainingValidationError('Only secure https:// links are allowed.', 'external_url')
    if parsed.username or parsed.password:
        raise TrainingValidationError('Links with a user name or password are not allowed.', 'external_url')
    host = (parsed.hostname or '').lower()
    if parsed.port not in (None, 443) or not _public_host(host):
        raise TrainingValidationError('The link must point to a public website.', 'external_url')

    if host in _YT_HOSTS or host == 'youtu.be':
        vid = ''
        if host == 'youtu.be':
            vid = parsed.path.strip('/').split('/')[0]
        elif parsed.path == '/watch':
            vid = (parse_qs(parsed.query).get('v') or [''])[0]
        else:
            parts = [p for p in parsed.path.split('/') if p]
            if len(parts) >= 2 and parts[0] in ('embed', 'shorts', 'live', 'v'):
                vid = parts[1]
        if not _YT_ID.match(vid or ''):
            raise TrainingValidationError('That YouTube link has no valid video id.', 'external_url')
        return {'url': f'https://www.youtube.com/watch?v={vid}', 'provider': 'youtube', 'embed_id': vid}

    if host in _VIMEO_HOSTS:
        parts = [p for p in parsed.path.split('/') if p]
        vid = next((p for p in parts if p.isdigit()), '')
        if not vid:
            raise TrainingValidationError('That Vimeo link has no video id.', 'external_url')
        return {'url': f'https://vimeo.com/{vid}', 'provider': 'vimeo', 'embed_id': vid}

    if parsed.path.lower().endswith(_DIRECT_EXTS):
        return {'url': url, 'provider': 'direct', 'embed_id': ''}

    raise TrainingValidationError(
        'Supported links: YouTube, Vimeo, or a direct https link to an .mp4 / .webm file.', 'external_url')
