"""
Server-side face check from ONE small face picture per punch (TEAM_CONTEXT plan Phase 3, FACE_SERVER_CROP_CHECK).

Why: liveness and the 128-number descriptor are computed in the browser, so the server only ever saw numbers - a
tampered page or a virtual camera (an injection attack, CEN/TS 18099) could send a stolen descriptor. With this check
the capture flow also sends one small aligned face picture (services_face_signals 'face_crop'); here the server
computes its OWN descriptor from that picture with dlib's ResNet model (the model face-api.js's recognition net was
ported from) and compares it with:
  * the descriptor the browser sent      -> client_distance    (a mismatch means the numbers did not come from this face)
  * the employee's stored references     -> reference_distance (the usual 0.60 identity limit)

Modes: off (nothing), record (numbers written on the attempt row, never decides), enforce (refuse when the picture is
missing/unreadable/has no single face, the model is unavailable, or either distance is over its limit - fails CLOSED,
user decision 2026-12-03).

Privacy: the picture arrives base64 in the signals (held only Fernet-encrypted in the cache for at most
SIGNALS_TTL_SECONDS = 3 minutes, deleted when the punch reads it), is decoded and checked in memory here, and is never
written to disk, the database or a log. Only the status and distances are kept, with the mode and limits in effect.
It is accepted only while the check is on, and only from someone who has agreed to the v3 notice that describes it
(services_face_notice): anyone else is SKIPPED (status no_notice) - their picture is not looked at and they are never
refused by this check, even in enforce mode.

Model files: public-domain (CC0) dlib models, downloaded by `manage.py face_server_models` into FACE_SERVER_MODEL_DIR
and verified against pinned SHA-256 hashes before every first load. The `dlib` package is optional (requirements-
face-server.txt): without it, or without the files, the check reports 'unavailable'.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from django.conf import settings

logger = logging.getLogger(__name__)

MODE_OFF, MODE_RECORD, MODE_ENFORCE = 'off', 'record', 'enforce'
MAX_CROP_BYTES = 48_000
MIN_CROP_SIDE = 96
MAX_CROP_SIDE = 320
_IMAGE_MAGIC = (b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n')

STATUS_OK = 'ok'
STATUS_NO_CROP = 'no_crop'
STATUS_BAD_CROP = 'bad_crop'
STATUS_NO_FACE = 'no_face'
STATUS_UNAVAILABLE = 'unavailable'
STATUS_ERROR = 'error'
# The person has not agreed to the notice that describes this check (v3): skipped, never refused.
STATUS_NO_NOTICE = 'no_notice'

# Pinned SHA-256 of the decompressed model files (github.com/davisking/dlib-models, verified 2026-12-04).
MODEL_FILES = {
    'recognition': ('dlib_face_recognition_resnet_model_v1.dat', '55533b28a95800a551ba546ba62fe69625c7e95a7061c338adffead08719da30'),
    'landmarks': ('shape_predictor_5_face_landmarks.dat', 'c4b1e9804792707d3a405c2c16a80a20269e6675021f64a41d30fffafbc41888'),
}


class CropError(ValueError):
    pass


@dataclass
class ServerCheck:
    status: str
    client_distance: Optional[float] = None
    reference_distance: Optional[float] = None
    elapsed_ms: int = 0
    refused: bool = False
    fields: dict = field(default_factory=dict)


def mode() -> str:
    """off | record | enforce: the server's FACE_SERVER_CROP_CHECK when set, otherwise the in-app switch."""
    from apps.attendance.services_face_switches import server_check_mode

    return server_check_mode()


def decode_crop(encoded) -> 'Image.Image':
    """Validated RGB picture from the base64 the browser sent. Raises CropError for anything unexpected."""
    from PIL import Image, UnidentifiedImageError

    if not isinstance(encoded, str) or not encoded:
        raise CropError('no picture')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CropError('not base64') from exc
    if len(raw) > MAX_CROP_BYTES or not raw.startswith(_IMAGE_MAGIC):
        raise CropError('not a small JPEG/PNG')
    try:
        image = Image.open(io.BytesIO(raw))
        if image.format not in ('JPEG', 'PNG'):
            raise CropError('unsupported format')
        width, height = image.size
        if not (MIN_CROP_SIDE <= width <= MAX_CROP_SIDE and MIN_CROP_SIDE <= height <= MAX_CROP_SIDE):
            raise CropError('unexpected size')  # checked BEFORE decoding pixels (no decompression bombs)
        image.load()
        return image.convert('RGB')
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise CropError('unreadable picture') from exc


class _DlibModels:
    """Loaded once per process, after the files' hashes are verified. Calls are serialised (one CPU-bound check at a
    time per process keeps memory flat and dlib's objects safe)."""

    _lock = threading.Lock()
    _loaded: Optional[tuple] = None
    _failed = False

    @classmethod
    def get(cls):
        if cls._loaded is not None or cls._failed:
            return cls._loaded
        with cls._lock:
            if cls._loaded is None and not cls._failed:
                cls._loaded = cls._load()
                cls._failed = cls._loaded is None
        return cls._loaded

    @classmethod
    def reset(cls) -> None:
        cls._loaded, cls._failed = None, False

    @staticmethod
    def _load():
        try:
            import dlib
        except ImportError:
            logger.warning('Server face check: the dlib package is not installed (requirements-face-server.txt).')
            return None
        directory = Path(getattr(settings, 'FACE_SERVER_MODEL_DIR', ''))
        paths = {}
        for key, (name, expected) in MODEL_FILES.items():
            path = directory / name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                logger.error('Server face check: model file %s is missing or its checksum is wrong.', name)
                return None
            paths[key] = str(path)
        return (dlib.get_frontal_face_detector(), dlib.shape_predictor(paths['landmarks']),
                dlib.face_recognition_model_v1(paths['recognition']))

    @classmethod
    def describe(cls, image) -> Optional[list]:
        """128-number descriptor of the single face in the picture; None when there is not exactly one."""
        import numpy as np

        models = cls.get()
        if models is None:
            raise RuntimeError('unavailable')
        detector, predictor, recogniser = models
        pixels = np.asarray(image)
        with cls._lock:
            faces = detector(pixels, 0) or detector(pixels, 1)
            if len(faces) != 1:
                return None
            shape = predictor(pixels, faces[0])
            return list(recogniser.compute_face_descriptor(pixels, shape))


def _distance(a: list, b) -> Optional[float]:
    from apps.attendance.services_face_templates import euclidean_distance

    try:
        return float(euclidean_distance(a, b))
    except (TypeError, ValueError):
        return None


def _reference_distance(registration, descriptor: list) -> Optional[float]:
    from apps.attendance.services_face_templates import best_match

    try:
        return float(best_match(registration, descriptor).distance)
    except (TypeError, ValueError):
        return None


def _measure(registration, submitted_embedding, signals: dict) -> ServerCheck:
    encoded = signals.get('face_crop')
    if not encoded:
        return ServerCheck(STATUS_NO_CROP)
    try:
        image = decode_crop(encoded)
    except CropError:
        return ServerCheck(STATUS_BAD_CROP)
    try:
        descriptor = _DlibModels.describe(image)
    except RuntimeError:
        return ServerCheck(STATUS_UNAVAILABLE)
    except Exception:  # noqa: BLE001 - never let the model crash a punch; the status records it
        logger.exception('Server face check failed')
        return ServerCheck(STATUS_ERROR)
    if descriptor is None:
        return ServerCheck(STATUS_NO_FACE)
    return ServerCheck(STATUS_OK, client_distance=_distance(descriptor, submitted_embedding),
                       reference_distance=_reference_distance(registration, descriptor))


def _limit(name: str, default: float) -> float:
    return float(getattr(settings, name, default) or default)


def limits() -> tuple[float, float]:
    """(max client distance, max reference distance) a refusal is judged against."""
    return (_limit('FACE_SERVER_CROP_MAX_CLIENT_DISTANCE', 0.45), _limit('FACE_SERVER_CROP_MAX_REFERENCE_DISTANCE', 0.60))


def is_refused(check: ServerCheck, current_mode: Optional[str] = None,
               limit_values: Optional[tuple[float, float]] = None) -> bool:
    """Enforce mode only. Fails closed: anything but a clean, matching result refuses. A skipped person never is."""
    if (current_mode or mode()) != MODE_ENFORCE or check.status == STATUS_NO_NOTICE:
        return False
    if check.status != STATUS_OK or check.client_distance is None or check.reference_distance is None:
        return True
    max_client, max_reference = limit_values or limits()
    return check.client_distance > max_client or check.reference_distance > max_reference


def evaluate(registration, submitted_embedding, signals: dict) -> Optional[ServerCheck]:
    """None when the check is off. Otherwise the result, with `fields` ready for the attempt row and `refused` set."""
    from apps.attendance.services_face_notice import needs_server_check_notice

    current_mode = mode()
    if current_mode == MODE_OFF:
        return None
    limit_values = limits()
    started = time.monotonic()
    if needs_server_check_notice(registration):
        check = ServerCheck(STATUS_NO_NOTICE)    # the picture (if any) is not looked at
    else:
        check = _measure(registration, submitted_embedding, signals)
    check.elapsed_ms = int((time.monotonic() - started) * 1000)
    check.refused = is_refused(check, current_mode, limit_values)
    check.fields = {
        'server_check_status': check.status, 'server_client_distance': check.client_distance,
        'server_reference_distance': check.reference_distance, 'server_check_ms': check.elapsed_ms,
        'server_check_mode': current_mode, 'server_max_client_distance': limit_values[0],
        'server_max_reference_distance': limit_values[1],
    }
    return check
