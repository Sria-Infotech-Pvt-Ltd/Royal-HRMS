"""
Which Face ID consent notice a person has seen, and the one-tap acknowledgement of the updated (v3) notice.

v3 adds the server face check (one small face picture per punch). Someone registered under v2 never saw it, so while
the server check is on (user decision, Dec 2026, "one-tap new consent"):
  * the browser shows them the v3 notice once, before the camera, at their next punch, and they tap Agree - no new
    registration. The answer travels with data the browser already loads (GET /face-capture-switches/ and
    GET /face-verification/status/ carry `server_check_notice_needed`), so the punch never waits for an extra request;
  * until they agree, the server check SKIPS them: their face picture is dropped unread (services_face_signals) and the
    attempt row records STATUS_NO_NOTICE - never a refusal, even in enforce mode (services_face_server_check).

The registration's consent_text_version (what was agreed at registration) is never rewritten: the acknowledgement is
kept next to it (notice_acknowledged_version / _at) and audited (AuditLog 'face_notice_acknowledged').
With the server check off nothing here runs a query and no notice is ever asked for.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from django.db import transaction
from django.utils import timezone

from core.responses import get_client_ip

from apps.attendance.models import (
    FACE_CONSENT_TEXT_VERSION_SERVER_CHECK, FaceRegistrationRequest, current_consent_text_version,
)

logger = logging.getLogger(__name__)

AUDIT_ACTION = 'face_notice_acknowledged'
NOT_REGISTERED_MESSAGE = 'You do not have an approved Face ID to update the notice for.'
_VERSION = re.compile(r'^v(\d+)$')


OUTDATED_CONSENT_CODE = 'consent_notice_outdated'
OUTDATED_CONSENT_MESSAGE = 'The Face ID notice has been updated. Please read the updated notice and agree to it again.'


class NoticeError(ValueError):
    """The acknowledgement cannot be recorded (user-facing message)."""


def version_number(version: str) -> int:
    """'v3' -> 3; anything else (blank, legacy, malformed) -> 0."""
    match = _VERSION.match(str(version or '').strip())
    return int(match.group(1)) if match else 0


def seen_notice_version(registration) -> int:
    """The newest notice this registration's person agreed to: at registration, or acknowledged later."""
    return max(version_number(getattr(registration, 'consent_text_version', '')),
               version_number(getattr(registration, 'notice_acknowledged_version', '')))


def needs_server_check_notice(registration) -> bool:
    """True when this registration's person has not yet agreed to the server face check notice (v3)."""
    if registration is None:
        return False
    return seen_notice_version(registration) < version_number(FACE_CONSENT_TEXT_VERSION_SERVER_CHECK)


def _server_check_on() -> bool:
    from apps.attendance.services_face_switches import server_check_mode

    return server_check_mode() != 'off'


def notice_needed_for(employee) -> bool:
    """For the browser: show the v3 notice before this person's next punch camera? Never (and no query) while off."""
    if not _server_check_on():
        return False
    from apps.attendance.services_face_policy import active_registration

    return needs_server_check_notice(active_registration(employee))


def outdated_consent_refusal(shown_version: str) -> Optional[dict]:
    """For a NEW registration: None when the notice the browser displayed is current enough; otherwise the error data
    (the server check is on and the person was shown the older notice, which does not describe it)."""
    required = current_consent_text_version()
    if version_number(shown_version) >= version_number(required):
        return None
    return {'code': OUTDATED_CONSENT_CODE, 'consent_text_version': required}


def acknowledge(request, version: str) -> FaceRegistrationRequest:
    """Records that the signed-in person agreed to the v3 notice, on THEIR OWN active approved registration only.
    Raises NoticeError. Idempotent: a second acknowledgement keeps the first time and writes no second audit row."""
    from apps.accounts.models import AuditLog

    if version != FACE_CONSENT_TEXT_VERSION_SERVER_CHECK:
        raise NoticeError('This notice version cannot be acknowledged here.')
    with transaction.atomic():
        registration: Optional[FaceRegistrationRequest] = (
            FaceRegistrationRequest.objects.select_for_update()
            .filter(employee=request.user, is_active=True, status=FaceRegistrationRequest.STATUS_APPROVED)
            .first()
        )
        if registration is None:
            raise NoticeError(NOT_REGISTERED_MESSAGE)
        if not needs_server_check_notice(registration):
            return registration
        registration.notice_acknowledged_version = version
        registration.notice_acknowledged_at = timezone.now()
        registration.save(update_fields=['notice_acknowledged_version', 'notice_acknowledged_at', 'updated_at'])
        AuditLog.objects.create(
            user=request.user, action=AUDIT_ACTION, module='attendance', object_id=str(registration.pk),
            branch=getattr(request.user, 'branch', '') or '', ip_address=get_client_ip(request),
            changes={'notice_version': version, 'consent_text_version': registration.consent_text_version},
        )
    logger.info('Face ID notice %s acknowledged by user=%s', version, request.user.pk)
    return registration
