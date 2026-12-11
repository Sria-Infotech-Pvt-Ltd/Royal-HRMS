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
