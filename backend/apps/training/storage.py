"""
Private storage for training files — reuses core.storage's authenticated
Cloudinary storage (nothing is ever public). Documents and thumbnails are
served through the API after an access check; uploaded videos are played
from a signed URL handed out only to users allowed to watch them.
"""
import functools
import logging
import re
import time
import uuid

import cloudinary.uploader
import cloudinary.utils
from django.conf import settings
from django.utils.deconstruct import deconstructible

from core.storage import AuthenticatedRawMediaCloudinaryStorage, _short_upload_name, _tenant_schema

logger = logging.getLogger(__name__)


@deconstructible
class AuthenticatedVideoCloudinaryStorage(AuthenticatedRawMediaCloudinaryStorage):
    """Same as the raw authenticated storage, as a Cloudinary *video* resource
    (streamable, seekable). Large files go up in chunks."""
    RESOURCE_TYPE = 'video'

    def _upload(self, name, content):
        import os
        options = {
            'use_filename': True, 'resource_type': 'video', 'tags': self.TAG, 'type': 'authenticated',
            'chunk_size': 20 * 1024 * 1024,
        }
        folder = os.path.dirname(name)
        if folder:
            options['folder'] = folder
        return cloudinary.uploader.upload_large(content, **options)

    def signed_playback_url(self, name, fmt: str = '') -> str:
        name = self._prepend_prefix(name)
        url, _options = cloudinary.utils.cloudinary_url(
            name, resource_type='video', type='authenticated', sign_url=True, secure=True,
            format=fmt or None, expires_at=int(time.time()) + 3600,
        )
        return url


def training_document_upload_path(instance, filename) -> str:
    return _short_upload_name(f'{_tenant_schema()}/training/docs', filename)


def training_video_upload_path(instance, filename) -> str:
    return _short_upload_name(f'{_tenant_schema()}/training/videos', filename)


def training_thumbnail_upload_path(instance, filename) -> str:
    return _short_upload_name(f'{_tenant_schema()}/training/thumbs', filename)


# ── MinIO (S3-compatible) storage for newly uploaded training videos ─────────
# Only TrainingMaterial.video_object_key points here; video_file (Cloudinary)
# is untouched, so videos uploaded before MinIO keep playing from Cloudinary
# whatever TRAINING_VIDEO_STORAGE says. Every key is
# '<tenant schema>/training/videos/<uuid4 hex>.mp4' and is checked against the
# current request's schema before it is signed, read or deleted, so one
# company can never reach another company's object. Signed URLs are never
# stored or logged.


MINIO_VIDEO_DIR = 'training/videos'
MINIO_VIDEO_CONTENT_TYPE = 'video/mp4'
_SCHEMA_RE = re.compile(r'^[a-z0-9_]{1,63}$')
_KEY_NAME_RE = re.compile(r'^[0-9a-f]{32}\.mp4$')
# Bounded memory: at most PART_SIZE x CONCURRENCY bytes of a video are in memory at once.
MINIO_PART_SIZE = 16 * 1024 * 1024
MINIO_UPLOAD_CONCURRENCY = 2


class MinioVideoError(Exception):
    """A MinIO video could not be stored or served; the message is safe to show."""


def minio_enabled() -> bool:
    """New training video uploads go to MinIO (TRAINING_VIDEO_STORAGE=minio)."""
    return getattr(settings, 'TRAINING_VIDEO_STORAGE', 'cloudinary') == 'minio'


def minio_video_max_mb() -> int:
    return int(getattr(settings, 'TRAINING_MINIO_VIDEO_MAX_MB', 500))


def signed_url_ttl_seconds() -> int:
    return max(60, min(int(getattr(settings, 'MINIO_SIGNED_URL_TTL_SECONDS', 1800)), 12 * 3600))


def _config() -> dict:
    cfg = {
        'endpoint': getattr(settings, 'MINIO_ENDPOINT_URL', ''), 'public': getattr(settings, 'MINIO_PUBLIC_URL', ''),
        'bucket': getattr(settings, 'MINIO_TRAINING_BUCKET', ''), 'access': getattr(settings, 'MINIO_ACCESS_KEY', ''),
        'secret': getattr(settings, 'MINIO_SECRET_KEY', ''), 'region': getattr(settings, 'MINIO_REGION', 'us-east-1'),
    }
    if not all(cfg[k] for k in ('endpoint', 'public', 'bucket', 'access', 'secret')):
        logger.error('MinIO training video storage is enabled but not fully configured')
        raise MinioVideoError('Video storage is not configured. Please contact the administrator.')
    return cfg


@functools.lru_cache(maxsize=4)
def _make_client(endpoint, access, secret, region):
    import boto3
    from botocore.config import Config
    return boto3.client(
        's3', endpoint_url=endpoint, aws_access_key_id=access, aws_secret_access_key=secret, region_name=region,
        config=Config(signature_version='s3v4', s3={'addressing_style': 'path'},
                      retries={'max_attempts': 3, 'mode': 'standard'}, connect_timeout=5, read_timeout=120),
    )


def _client(public: bool = False):
    """Internal endpoint for upload / delete; the public HTTPS endpoint only to sign playback URLs
    (signing is local — the public client never sends a request)."""
    cfg = _config()
    return _make_client(cfg['public'] if public else cfg['endpoint'], cfg['access'], cfg['secret'], cfg['region'])


def _bucket() -> str:
    return _config()['bucket']


def tenant_video_prefix() -> str:
    """'<schema>/training/videos/' for the company of this request; refused outside a company schema."""
    from django_tenants.utils import get_public_schema_name
    schema = _tenant_schema()
    if not schema or schema == get_public_schema_name() or not _SCHEMA_RE.match(schema):
        raise MinioVideoError('Videos can only be uploaded from a company account.')
    return f'{schema}/{MINIO_VIDEO_DIR}/'


def ensure_minio_ready() -> str:
    """Before reading an upload: a company schema and a complete configuration. Returns the prefix."""
    prefix = tenant_video_prefix()
    _config()
    return prefix


def new_video_key() -> str:
    return f'{tenant_video_prefix()}{uuid.uuid4().hex}.mp4'


def owns_video_key(key: str) -> bool:
    """The key is one of this company's training video objects (exact shape, no other prefix)."""
    try:
        prefix = tenant_video_prefix()
    except MinioVideoError:
        return False
    return bool(key) and key.startswith(prefix) and bool(_KEY_NAME_RE.match(key[len(prefix):]))


def upload_video(fileobj, key: str) -> None:
    """Multipart upload in fixed-size parts (bounded memory). s3transfer aborts the multipart upload
    itself when a part fails; anything left over is removed here so no partial object remains."""
    if not owns_video_key(key):
        raise MinioVideoError('The video could not be stored.')
    from boto3.s3.transfer import TransferConfig
    fileobj.seek(0)
    try:
        _client().upload_fileobj(
            fileobj, _bucket(), key,
            ExtraArgs={'ContentType': MINIO_VIDEO_CONTENT_TYPE, 'ContentDisposition': 'inline',
                       'CacheControl': 'private, max-age=0'},
            Config=TransferConfig(multipart_threshold=MINIO_PART_SIZE, multipart_chunksize=MINIO_PART_SIZE,
                                  max_concurrency=MINIO_UPLOAD_CONCURRENCY, use_threads=True),
        )
    except MinioVideoError:
        raise
    except Exception:
        logger.exception('MinIO upload failed for %s', key)
        delete_video(key)
        raise MinioVideoError('The video could not be uploaded to storage. Please try again.') from None


def delete_video(key: str) -> bool:
    """Delete one of this company's video objects. Never raises; refuses any other key."""
    if not owns_video_key(key):
        logger.warning('Refused to delete MinIO object outside this company: %r', key)
        return False
    try:
        _client().delete_object(Bucket=_bucket(), Key=key)
        return True
    except Exception:
        logger.exception('MinIO delete failed — manual cleanup needed for %s', key)
        return False


def delete_video_after_commit(key: str) -> None:
    """Delete once the surrounding transaction commits (nothing is deleted if it rolls back),
    and only when no material still points at the key."""
    from django.db import transaction

    def run():
        from apps.training.models import TrainingMaterial
        if TrainingMaterial.objects.filter(video_object_key=key).exists():
            logger.warning('MinIO object %s is still referenced; not deleted', key)
            return
        delete_video(key)

    transaction.on_commit(run)


def signed_video_url(key: str) -> str:
    """Temporary GET URL on the public endpoint. Raises MinioVideoError for a key of another company."""
    if not owns_video_key(key):
        raise MinioVideoError('Not found.')
    return _client(public=True).generate_presigned_url(
        'get_object', Params={'Bucket': _bucket(), 'Key': key}, ExpiresIn=signed_url_ttl_seconds())


def download_video(key: str, path: str) -> None:
    """Copy one of this company's MinIO videos to a local file (for HLS conversion)."""
    if not owns_video_key(key):
        raise MinioVideoError('Not found.')
    from boto3.s3.transfer import TransferConfig
    _client().download_file(_bucket(), key, path, Config=TransferConfig(
        multipart_threshold=MINIO_PART_SIZE, multipart_chunksize=MINIO_PART_SIZE,
        max_concurrency=MINIO_UPLOAD_CONCURRENCY, use_threads=True))


# ── HLS streaming copies (apps/training/hls.py) ──────────────────────────────
# '<schema>/training/hls/<material uuid hex>/<generation hex>/' holds one complete
# conversion: an HLS stream (master.m3u8, '<variant>/index.m3u8', '<variant>/seg_NNNNN.ts')
# or one optimized MP4 (optimized.mp4).
# Every conversion writes a new generation, so a retry or an interrupted run can
# never overwrite the stream that is being played; the material row points at the
# published generation only after every file was uploaded and validated.

MINIO_HLS_DIR = 'training/hls'
HLS_CONTENT_TYPES = {'.m3u8': 'application/vnd.apple.mpegurl', '.ts': 'video/mp2t', '.mp4': 'video/mp4'}
OPTIMIZED_MP4_NAME = 'optimized.mp4'
_HEX32 = r'[0-9a-f]{32}'
_HLS_FILE_RE = re.compile(
    rf'^{_HEX32}/{_HEX32}/(master\.m3u8|optimized\.mp4|[a-z0-9]{{2,8}}/(index\.m3u8|seg_\d{{5}}\.ts))$')
_HLS_DIR_RE = re.compile(rf'^{_HEX32}/({_HEX32}/)?$')


def tenant_hls_prefix() -> str:
    return tenant_video_prefix()[:-len(MINIO_VIDEO_DIR) - 1] + f'{MINIO_HLS_DIR}/'


def material_hls_dir(material_id) -> str:
    return f'{tenant_hls_prefix()}{uuid.UUID(str(material_id)).hex}/'


def new_hls_prefix(material_id) -> str:
    return f'{material_hls_dir(material_id)}{uuid.uuid4().hex}/'


def _hls_rel(key: str) -> str | None:
    try:
        prefix = tenant_hls_prefix()
    except MinioVideoError:
        return None
    return key[len(prefix):] if key and key.startswith(prefix) else None


def owns_hls_key(key: str) -> bool:
    """One of this company's HLS files (exact shape, no other prefix)."""
    rel = _hls_rel(key)
    return rel is not None and bool(_HLS_FILE_RE.match(rel))


def owns_hls_dir(prefix: str) -> bool:
    """This company's '<material>/' or '<material>/<generation>/' HLS directory."""
    rel = _hls_rel(prefix)
    return rel is not None and bool(_HLS_DIR_RE.match(rel))


def upload_hls_file(path: str, key: str) -> None:
    if not owns_hls_key(key):
        raise MinioVideoError('The video could not be stored.')
    ctype = HLS_CONTENT_TYPES.get(key[key.rfind('.'):], 'application/octet-stream')
    extra = {'ContentType': ctype, 'CacheControl': 'private, max-age=0'}
    if ctype == MINIO_VIDEO_CONTENT_TYPE:
        extra['ContentDisposition'] = 'inline'                      # same headers as the original MP4
    _client().upload_file(path, _bucket(), key, ExtraArgs=extra)


def read_hls_text(key: str) -> str:
    """A playlist of this company's stream (small text file)."""
    if not owns_hls_key(key) or not key.endswith('.m3u8'):
        raise MinioVideoError('Not found.')
    body = _client().get_object(Bucket=_bucket(), Key=key)['Body']
    try:
        return body.read(2 * 1024 * 1024).decode('utf-8')
    finally:
        body.close()


def signed_hls_url(key: str, ttl: int | None = None) -> str:
    """Temporary GET URL for one HLS file (segments). Signing is local — no request is sent."""
    if not owns_hls_key(key):
        raise MinioVideoError('Not found.')
    return _client(public=True).generate_presigned_url(
        'get_object', Params={'Bucket': _bucket(), 'Key': key}, ExpiresIn=ttl or signed_url_ttl_seconds())


def list_hls_children(prefix: str) -> list[str]:
    """Immediate sub-directories of one of this company's HLS directories (or of the company's HLS root)."""
    if prefix != tenant_hls_prefix() and not owns_hls_dir(prefix):
        raise MinioVideoError('Not found.')
    out, token = [], None
    while True:
        kw = {'Bucket': _bucket(), 'Prefix': prefix, 'Delimiter': '/'}
        if token:
            kw['ContinuationToken'] = token
        page = _client().list_objects_v2(**kw)
        out += [p['Prefix'] for p in page.get('CommonPrefixes', [])]
        if page.get('IsTruncated') is not True:
            return out
        token = page.get('NextContinuationToken')


def delete_hls_dir(prefix: str) -> bool:
    """Delete every object under one of this company's HLS directories. Never raises; refuses any
    other prefix (in particular the original videos and other companies)."""
    if not owns_hls_dir(prefix):
        logger.warning('Refused to delete HLS objects outside this company: %r', prefix)
        return False
    try:
        client, bucket, token = _client(), _bucket(), None
        while True:
            kw = {'Bucket': bucket, 'Prefix': prefix}
            if token:
                kw['ContinuationToken'] = token
            page = client.list_objects_v2(**kw)
            keys = [{'Key': o['Key']} for o in page.get('Contents', []) if o['Key'].startswith(prefix)]
            for i in range(0, len(keys), 1000):
                client.delete_objects(Bucket=bucket, Delete={'Objects': keys[i:i + 1000], 'Quiet': True})
            if page.get('IsTruncated') is not True:
                return True
            token = page.get('NextContinuationToken')
    except Exception:
        logger.exception('HLS cleanup failed — manual cleanup needed for %s', prefix)
        return False


def delete_material_hls_after_commit(material_id) -> None:
    """All HLS generations of a deleted material, once the deletion commits."""
    from django.db import transaction
    try:
        prefix = material_hls_dir(material_id)
    except MinioVideoError:
        return
    transaction.on_commit(lambda: delete_hls_dir(prefix))
