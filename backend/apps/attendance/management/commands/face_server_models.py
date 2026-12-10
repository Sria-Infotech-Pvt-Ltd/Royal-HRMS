"""
Downloads (or checks) the two public-domain dlib model files the server-side face check needs (plan Phase 3):

    python manage.py face_server_models            # download into FACE_SERVER_MODEL_DIR, verify, keep
    python manage.py face_server_models --check    # only verify what is there

Source: github.com/davisking/dlib-models (README: released into the public domain / CC0; the 68-point models with the
non-commercial iBUG restriction are NOT used). HTTPS only. Both the downloaded .bz2 and the decompressed .dat must
match the pinned SHA-256 or nothing is written. Written atomically (temp file, then rename). Never committed to git
(backend/face_models/ is git-ignored). Also needs the optional packages in requirements-face-server.txt.
"""
from __future__ import annotations

import bz2
import hashlib
import os
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.attendance.services_face_server_check import MODEL_FILES

SOURCE = 'https://github.com/davisking/dlib-models/raw/master/{name}.bz2'
COMPRESSED_SHA256 = {
    'dlib_face_recognition_resnet_model_v1.dat': 'abb1f61041e434465855ce81c2bd546e830d28bcbed8d27ffbe5bb408b11553a',
    'shape_predictor_5_face_landmarks.dat': '6e787bbebf5c9efdb793f6cd1f023230c4413306605f24f299f12869f95aa472',
}
MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024
TIMEOUT_SECONDS = 120


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _download(name: str) -> bytes:
    import requests

    with requests.get(SOURCE.format(name=name), stream=True, timeout=TIMEOUT_SECONDS) as response:
        response.raise_for_status()
        chunks, size = [], 0
        for chunk in response.iter_content(chunk_size=1 << 20):
            size += len(chunk)
            if size > MAX_DOWNLOAD_BYTES:
                raise CommandError(f'{name}: download larger than expected - refused.')
            chunks.append(chunk)
    return b''.join(chunks)


def _write_atomically(path: Path, data: bytes) -> None:
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix='.download-')
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(data)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Command(BaseCommand):
    help = 'Download / verify the public-domain dlib model files for the server-side face check.'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true', help='Only verify the files already present.')

    def handle(self, *args, **options):
        directory = Path(settings.FACE_SERVER_MODEL_DIR)
        directory.mkdir(parents=True, exist_ok=True)
        problems = 0
        for name, expected in MODEL_FILES.values():
            path = directory / name
            if path.is_file() and _sha256(path.read_bytes()) == expected:
                self.stdout.write(f'  {name}: present and verified')
                continue
            if options['check']:
                self.stdout.write(f'  {name}: MISSING or checksum wrong')
                problems += 1
                continue
            compressed = _download(name)
            if _sha256(compressed) != COMPRESSED_SHA256[name]:
                raise CommandError(f'{name}: downloaded file does not match the pinned checksum - nothing written.')
            data = bz2.decompress(compressed)
            if _sha256(data) != expected:
                raise CommandError(f'{name}: decompressed file does not match the pinned checksum - nothing written.')
            _write_atomically(path, data)
            self.stdout.write(f'  {name}: downloaded and verified')
        if problems:
            raise CommandError(f'{problems} model file(s) missing or wrong - run without --check to download.')
        self.stdout.write('Server face check model files are ready.')
