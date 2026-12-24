"""
Access-controlled ImageKit storage for sensitive per-employee documents
(expense receipts, separation documents, leave documents, email template
attachments, employee documents, custom-field files).

The project's global default storage (ImageKitStorage) uploads every file as
public — anyone with the URL can fetch it, no session/signature/expiry
required. AuthenticatedImageKitStorage fixes this for sensitive documents by
uploading with is_private_file=True and only ever handing out a short-lived
signed URL (mirrors the expiring-link pattern already used by
EmailTemplateAttachmentSerializer.get_url).

ImageKit's delete API takes a file_id, not a path — unlike Django's
Storage.delete(name), there's no delete-by-path endpoint. _resolve_file_id()
looks the file up by its exact name within its folder first.
"""
from __future__ import annotations

import logging
import os
import time
from types import SimpleNamespace

from django.conf import settings
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
import httpx
from imagekitio import APIConnectionError, APITimeoutError, ImageKit

logger = logging.getLogger(__name__)

SIGNED_URL_TTL_SECONDS = 7200  # 2 hours

# ImageKit's search/list index is eventually consistent — a file uploaded
# moments ago (e.g. replacing a profile photo right after first setting it)
# can briefly 404 out of assets.list() even though the upload itself already
# succeeded. Retried with backoff so delete() doesn't silently no-op and
# orphan the file on a fast upload-then-replace.
_RESOLVE_RETRY_DELAYS = (0, 0.5, 1.5)

_client: ImageKit | None = None

# The SDK default is a 60 s timeout with 2 retries, so ONE stalled connection could hold a request open for up to 3 minutes while the
# browser had long since given up (Daphne then logged "took too long to shut down and was killed"). Bounded instead: a connection that
# cannot be made in 5 s fails fast, and an upload that makes NO progress for 30 s fails. These are per-chunk inactivity limits, not a
# cap on the whole transfer, so a slow-but-moving upload of a 5 MB file is not cut off. One retry covers a dropped connection.
STORAGE_TIMEOUT = httpx.Timeout(connect=5.0, read=30.0, write=30.0, pool=5.0)
STORAGE_MAX_RETRIES = 1


class StorageUnavailable(Exception):
    """Storage did not answer in time or could not be reached. Safe to retry: nothing was stored."""


class _OfflineImageKit:
    """The ImageKit client used while the test suite runs (settings.IMAGEKIT_OFFLINE): uploads, look-ups and deletes are kept in
    memory, so tests never reach the network with placeholder keys. URLs are built by the real SDK helper, which works offline."""

    def __init__(self, real: ImageKit):
        self.helper = real.helper
        self._stored: dict[str, str] = {}   # stored path ("/folder/name") -> file id
        self._uploads = 0
        self.files = self
        self.assets = self

    def upload(self, *, file, file_name, folder, is_private_file=False, **_ignored):
        self._uploads += 1
        file_id = f'offline-{self._uploads}'
        # Like ImageKit's default use_unique_file_name: every stored name gets a unique suffix, so a re-upload is a new file.
        stem, extension = os.path.splitext(file_name)
        file_name = f'{stem}_{self._uploads}{extension}'
        path = f'{folder.rstrip("/")}/{file_name}'
        self._stored[path] = file_id
        return SimpleNamespace(file_path=path, file_id=file_id, name=file_name)

    def delete(self, file_id):
        self._stored = {path: stored_id for path, stored_id in self._stored.items() if stored_id != file_id}

    def list(self, *, path, search_query='', **_ignored):
        wanted = search_query.split('"')[1] if search_query.count('"') >= 2 else ''
        target = f'{path.rstrip("/")}/{wanted}'
        return [SimpleNamespace(file_id=self._stored[target])] if target in self._stored else []


def _get_client() -> ImageKit:
    global _client
    if _client is None:
        real = ImageKit(private_key=settings.IMAGEKIT_PRIVATE_KEY, timeout=STORAGE_TIMEOUT, max_retries=STORAGE_MAX_RETRIES)
        _client = _OfflineImageKit(real) if getattr(settings, 'IMAGEKIT_OFFLINE', False) else real
    return _client


def get_signed_url(name: str, ttl: int = SIGNED_URL_TTL_SECONDS) -> str:
    """Signed, expiring URL for a private file's stored path — shared by
    AuthenticatedImageKitStorage.url() and every view/serializer that mints
    its own signed link for a document (see apps.accounts.views/serializers)."""
    return _get_client().helper.build_url(
        url_endpoint=settings.IMAGEKIT_URL_ENDPOINT,
        src=f'/{name}',
        signed=True,
        expires_in=ttl,
    )


def _resolve_file_id(name: str) -> str | None:
    # Django's Storage.generate_filename() runs `name` through
    # os.path.normpath() before it ever reaches here — on Windows that turns
    # the forward-slash paths every upload_to function below returns (e.g.
    # "documents/2026/09/file.csv") into backslash paths, which ImageKit's
    # API rejects outright ("invalid value for folder parameter"). ImageKit
    # paths are always forward-slash, on every OS — normalize unconditionally
    # rather than only on Windows, so this can't regress if it's ever run
    # somewhere the separator handling differs.
    name = name.replace('\\', '/')
    folder = os.path.dirname(name)
    file_name = os.path.basename(name)
    client = _get_client()
    for delay in _RESOLVE_RETRY_DELAYS:
        if delay:
            time.sleep(delay)
        results = client.assets.list(
            path=f'/{folder}' if folder else '/',
            search_query=f'name="{file_name}"',
            type='file',
            limit=1,
        )
        if results:
            return results[0].file_id
    return None


@deconstructible
class ImageKitStorage(Storage):
    """Public-by-default — matches how RawMediaCloudinaryStorage behaved for
    profile photos / company logos, where a plain permanent URL is needed for
    long-lived <img> caching."""

    is_private_file = False

    def _save(self, name, content):
        # See _resolve_file_id()'s comment above — same normpath-on-Windows
        # issue applies here, at the point of upload rather than delete.
        name = name.replace('\\', '/')
        folder = os.path.dirname(name)
        file_name = os.path.basename(name)
        content.seek(0)
        try:
            response = _get_client().files.upload(
                file=content.read(),
                file_name=file_name,
                folder=f'/{folder}' if folder else '/',
                is_private_file=self.is_private_file,
            )
        except (APITimeoutError, APIConnectionError) as exc:
            # Logged with the type only (never the file name or content); callers turn this into a clear "try again" answer.
            logger.warning('ImageKit upload did not complete (%s); nothing was stored.', type(exc).__name__)
            raise StorageUnavailable('The file storage did not respond in time.') from exc
        return response.file_path.lstrip('/')

    def exists(self, name):
        # ImageKit assigns a unique filename on collision itself
        # (use_unique_file_name defaults to True) — Django doesn't need to
        # pre-check, matching how the Cloudinary backend behaved.
        return False

    def get_available_name(self, name, max_length=None):
        return name

    def delete(self, name):
        file_id = _resolve_file_id(name)
        if file_id:
            _get_client().files.delete(file_id)
        else:
            logger.warning('Could not resolve an ImageKit file_id for %r — nothing deleted (orphaned on ImageKit).', name)

    def url(self, name):
        return _get_client().helper.build_url(
            url_endpoint=settings.IMAGEKIT_URL_ENDPOINT,
            src=f'/{name}',
        )

    def size(self, name):
        raise NotImplementedError('ImageKitStorage does not support size() — not needed anywhere in this codebase.')

    def _open(self, name, mode='rb'):
        raise NotImplementedError('ImageKitStorage does not support reading files back into Django — use .url() to fetch them.')


class AuthenticatedImageKitStorage(ImageKitStorage):
    """Every upload is stored with is_private_file=True — the plain
    ik.imagekit.io/.../name URL 401s for these; only a freshly generated
    signed URL from url() below can fetch them."""

    is_private_file = True

    def url(self, name):
        return get_signed_url(name)


# Historical migrations (accounts 0079-0082, hrms 0023) reference this name
# directly in their field= kwargs — Django imports every migration to build
# its graph, even already-applied ones, so this alias must stay importable
# until those migrations are squashed. Not dead code despite the name.
AuthenticatedRawMediaCloudinaryStorage = AuthenticatedImageKitStorage


def expense_receipt_upload_path(instance, filename) -> str:
    return f'expenses/receipts/{filename}'


def separation_request_upload_path(instance, filename) -> str:
    return f'separation_documents/{filename}'


def separation_document_upload_path(instance, filename) -> str:
    return f'separation_documents/{filename}'


def leave_document_upload_path(instance, filename) -> str:
    return f'leave_documents/{filename}'


def employee_document_submission_upload_path(instance, filename) -> str:
    return f'employee_document_submissions/{filename}'


def document_center_upload_path(instance, filename) -> str:
    # Matches the year/month partitioning the old upload_to='documents/%Y/%m/'
    # string gave for free — a callable upload_to doesn't get Django's
    # automatic strftime substitution, so it's done by hand here.
    from django.utils import timezone
    stamp = timezone.now().strftime('%Y/%m')
    return f'documents/{stamp}/{filename}'


def announcement_attachment_upload_path(instance, filename) -> str:
    # Private (AuthenticatedImageKitStorage on the model): reached only through a signed, expiring URL minted after the viewer's
    # access to the announcement has been checked. `filename` is always a server-generated name, never the uploaded one.
    return f'announcements/{filename}'


def email_template_attachment_upload_path(instance, filename) -> str:
    return f'email_template_attachments/{filename}'


def profile_photo_upload_path(instance, filename) -> str:
    # Public-by-design (rendered as a plain <img src>, shown in employee
    # directories) — unlike the categories above this deliberately keeps
    # the default public storage rather than AuthenticatedImageKitStorage,
    # since a signed/expiring URL would break long-lived <img> caching.
    return f'profile_photos/{filename}'


def company_logo_upload_path(instance, filename) -> str:
    # Same reasoning as profile_photo_upload_path — a company logo is
    # intentionally public (shown pre-login) via PublicCompanyBrandingView.
    return f'company/{filename}'


def letter_page_image_upload_path(instance, filename) -> str:
    # The banner and footer band printed on every letter page. They are company branding (not personal data), like the company logo.
    return f'letters/{filename}'


def email_design_image_upload_path(instance, filename) -> str:
    # The banner and footer pictures of the mail design. Company branding, like the logo.
    return f'email_design/{filename}'
