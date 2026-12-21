"""Announcement lifecycle endpoints: create (draft / publish / schedule), edit, delete a draft, publish, archive and mark read.

The create and edit/delete handlers are mixins used by the list and detail views in views.py (so the URLs stay the same); the rest
are their own views. Every state change goes through services_publish, which is idempotent.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.views import APIView

from core.permissions import HasCompletedOnboardingStatus, has_perm
from core.responses import error, first_error, get_client_ip, success

from apps.accounts.models import AuditLog
from apps.announcements.models import Announcement
from apps.announcements.serializers import AnnouncementSerializer, AnnouncementWriteSerializer
from apps.announcements.services_announcement_write import ScheduleError, create_announcement, update_announcement
from apps.announcements.services_announcements_visibility import (
    manageable_announcements, owns_or_administers, visible_announcements,
)
from apps.announcements.services_attachment_changes import apply_changes, precheck
from apps.announcements.services_attachments import AttachmentError, delete_stored_files
from apps.announcements.services_feed import decorate, mark_read, unread_count
from apps.announcements.services_publish import LifecycleError, archive_announcement, publish_announcement

logger = logging.getLogger(__name__)

_DENIED = 'You can only change announcements you posted.'
_DELETABLE = (Announcement.STATUS_DRAFT, Announcement.STATUS_SCHEDULED)


class CanCreateAnnouncements(BasePermission):
    def has_permission(self, request, view) -> bool:
        return bool(request.user and request.user.is_authenticated and has_perm(request.user, 'announcements.create'))


class CanEditAnnouncements(BasePermission):
    def has_permission(self, request, view) -> bool:
        return bool(request.user and request.user.is_authenticated and has_perm(request.user, 'announcements.edit'))


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _attachment_input(data: dict) -> dict:
    """The attachment part of a validated payload. `links` is None when the request did not mention links at all."""
    return {
        'images':     list(data.get('images', [])),
        'documents':  list(data.get('documents', [])),
        'remove_ids': set(data.get('remove_attachment_ids', [])),
        'links':      data['links'] if 'links' in data else None,
    }


def _payload(request, announcement_id: int, publish_result: dict | None = None) -> dict:
    """The announcement as the list shows it, plus what publishing did (when it was asked for)."""
    announcement = decorate(Announcement.objects.filter(pk=announcement_id), request.user).get()
    data = dict(AnnouncementSerializer(announcement, context={'request': request}).data)
    if publish_result is not None:
        data['publish_result'] = publish_result
    return data


def _publish_message(result: dict) -> str:
    if result['status'] == Announcement.STATUS_SCHEDULED:
        return 'Announcement scheduled.'
    if result['status'] == Announcement.STATUS_ARCHIVED:
        return 'This announcement is archived.'
    if not result['changed']:
        return 'This announcement is already published.'
    return f"Announcement published to {result['recipients']} employee{'s' if result['recipients'] != 1 else ''}."


def _audit(request, action: str, announcement: Announcement, changes: dict) -> None:
    AuditLog.objects.create(
        user=request.user, action=action, module='announcements', object_id=str(announcement.pk),
        changes={'title': announcement.title, **changes}, ip_address=get_client_ip(request),
    )


# ─── Create / edit / delete (mixed into views.py) ─────────────────────────────

class AnnouncementCreateMixin:
    """POST /announcements/ — action "draft" saves a draft; "publish" (the default, for older clients) publishes or schedules."""

    @transaction.atomic
    def post(self, request):
        serializer = AnnouncementWriteSerializer(data=request.data, context={'creating': True})
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        data = serializer.validated_data
        extras = _attachment_input(data)
        try:
            precheck(None, images=extras['images'], documents=extras['documents'], remove_ids=extras['remove_ids'])
        except AttachmentError as exc:
            return error(str(exc))
        announcement = create_announcement(data, request.user)
        try:
            attachment_changes = apply_changes(announcement, **extras)
        except AttachmentError as exc:
            transaction.set_rollback(True)     # nothing of this announcement is kept
            return error(str(exc))
        action = data.get('action', 'publish')
        _audit(request, 'announcement_created', announcement, {
            'status': announcement.status, 'action': action, 'category': announcement.category,
            'visibility': announcement.visibility, 'priority': announcement.priority, **attachment_changes,
        })
        result = None
        if action == 'publish':
            result = publish_announcement(announcement.id, actor=request.user, ip_address=get_client_ip(request))
        message = _publish_message(result) if result else 'Draft saved.'
        return success(message, _payload(request, announcement.pk, result), http_status=status.HTTP_201_CREATED)


class AnnouncementChangeMixin:
    """PUT/PATCH /announcements/<pk>/ (announcements.edit + author or settings.edit) and DELETE (drafts and scheduled only)."""

    def _get_for_change(self, request, pk: int) -> Announcement:
        announcement = get_object_or_404(manageable_announcements(request.user).select_for_update(), pk=pk)
        self.check_object_permissions(request, announcement)
        return announcement

    def put(self, request, pk: int):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def post(self, request, pk: int):
        return self.put(request, pk)

    @transaction.atomic
    def _update(self, request, pk: int, *, partial: bool):
        announcement = self._get_for_change(request, pk)
        serializer = AnnouncementWriteSerializer(data=request.data, partial=partial)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        data = serializer.validated_data
        extras = _attachment_input(data)
        try:
            precheck(announcement, images=extras['images'], documents=extras['documents'], remove_ids=extras['remove_ids'])
            changes = update_announcement(announcement, data, partial=partial)
            attachment_changes = apply_changes(announcement, **extras)     # links and attachments not mentioned are kept
        except LifecycleError as exc:
            transaction.set_rollback(True)
            return error(str(exc), http_status=status.HTTP_409_CONFLICT)
        except ScheduleError as exc:
            transaction.set_rollback(True)
            return error(str(exc), data=exc.errors)
        except AttachmentError as exc:
            transaction.set_rollback(True)
            return error(str(exc))
        _audit(request, 'announcement_updated', announcement, {'status': announcement.status, **changes, **attachment_changes})
        result = None
        if data.get('action') == 'publish':
            result = publish_announcement(announcement.id, actor=request.user, ip_address=get_client_ip(request))
        message = _publish_message(result) if result else 'Announcement updated.'
        return success(message, _payload(request, announcement.pk, result))

    @transaction.atomic
    def delete(self, request, pk: int):
        announcement = self._get_for_change(request, pk)
        if announcement.status not in _DELETABLE:
            return error('Published announcements are archived, not deleted.', http_status=status.HTTP_409_CONFLICT)
        stored_files = [attachment.file.name for attachment in announcement.attachments.all()]
        _audit(request, 'announcement_draft_deleted', announcement, {'status': announcement.status})
        announcement.delete()
        if stored_files:
            transaction.on_commit(lambda: delete_stored_files(stored_files))
        return success('Draft deleted.')


# ─── Publish / archive / read ─────────────────────────────────────────────────

class AnnouncementPublishView(APIView):
    """POST /announcements/<pk>/publish/ — a draft is published now, or scheduled when its publish time is in the future. Asking
    again (a double click, a retry) changes nothing and notifies nobody twice."""
    permission_classes = [IsAuthenticated, CanCreateAnnouncements, HasCompletedOnboardingStatus]

    def post(self, request, pk: int):
        announcement = get_object_or_404(manageable_announcements(request.user), pk=pk)
        if not owns_or_administers(request.user, announcement):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        result = publish_announcement(announcement.id, actor=request.user, ip_address=get_client_ip(request))
        return success(_publish_message(result), _payload(request, announcement.pk, result))


class AnnouncementArchiveView(APIView):
    """POST /announcements/<pk>/archive/ — a published (or expired) announcement is hidden from employees and kept."""
    permission_classes = [IsAuthenticated, CanEditAnnouncements, HasCompletedOnboardingStatus]

    def post(self, request, pk: int):
        announcement = get_object_or_404(manageable_announcements(request.user), pk=pk)
        if not owns_or_administers(request.user, announcement):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            archive_announcement(announcement.id, actor=request.user, ip_address=get_client_ip(request))
        except LifecycleError as exc:
            return error(str(exc), http_status=status.HTTP_409_CONFLICT)
        return success('Announcement archived.', _payload(request, announcement.pk))


class AnnouncementReadView(APIView):
    """POST /announcements/<pk>/read/ — the signed-in person has read it: their recipient row and bell item are marked read."""
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, pk: int):
        from apps.notifications.models import Notification

        announcement = visible_announcements(request.user).filter(pk=pk).first()
        if announcement is None:
            return error('Announcement not found.', http_status=status.HTTP_404_NOT_FOUND)
        mark_read(announcement, request.user)
        return success('Marked as read.', {
            'id':                        announcement.id,
            'is_read':                   True,
            'unread_count':              unread_count(request.user),
            'notification_unread_count': Notification.objects.filter(user=request.user, is_read=False).count(),
        })
