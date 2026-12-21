"""Creating and editing an announcement's fields (validated data from AnnouncementWriteSerializer). Publishing is not done here:
the views call services_publish.publish_announcement() afterwards when the request asks for it.

Rules for an edit:
  - a draft or scheduled announcement can change anything, including its publish time;
  - a published (or expired) or archived one keeps its audience and publish time: the people it reached are already recorded,
    so changing who it is for would make the recipient and read counts wrong. Editing it never notifies anyone again;
  - a scheduled announcement whose publish time is cleared goes back to draft (nothing would ever publish it otherwise).
"""
from __future__ import annotations

from apps.announcements.models import Announcement
from apps.announcements.serializers import schedule_error
from apps.announcements.services_publish import LifecycleError

# Fields copied as they are. A full update (PUT) falls back to the default for any that is missing, as before.
_PLAIN_FIELDS = {
    'title': None, 'body': None, 'category': None, 'is_pinned': False, 'send_email': False,
    'notify_in_app': True, 'priority': Announcement.PRIORITY_NORMAL, 'expires_at': None,
}
_REQUIRED_FIELDS = ('title', 'body', 'category')     # always present in a full update (the serializer requires them)
_AUDIENCE_FIELDS = ('visibility', 'target_org_unit', 'target_branch')
_LOCKED_STATUSES = (Announcement.STATUS_PUBLISHED, Announcement.STATUS_ARCHIVED)


class ScheduleError(Exception):
    """The publish/expiry times do not fit together (answered with 400 and the field errors)."""

    def __init__(self, errors: dict):
        super().__init__(next(iter(errors.values())))
        self.errors = errors


def create_announcement(data: dict, posted_by) -> Announcement:
    """A new draft. publish_announcement() decides what happens next."""
    return Announcement.objects.create(
        title=data['title'], body=data['body'], category=data['category'], visibility=data['visibility'],
        target_org_unit=data.get('target_org_unit'), target_branch=data.get('target_branch'),
        is_pinned=data.get('is_pinned', False), send_email=data.get('send_email', False),
        notify_in_app=data.get('notify_in_app', True), priority=data.get('priority', Announcement.PRIORITY_NORMAL),
        publish_at=data.get('publish_at'), expires_at=data.get('expires_at'),
        status=Announcement.STATUS_DRAFT, posted_by=posted_by,
    )


def update_announcement(announcement: Announcement, data: dict, *, partial: bool) -> dict:
    """Apply an edit and save. Returns the changed fields as {field: {'before': ..., 'after': ...}} for the audit log."""
    is_locked = announcement.status in _LOCKED_STATUSES
    wanted = _wanted_values(announcement, data, partial)
    if is_locked:
        _refuse_locked_changes(announcement, wanted, data.get('action'))
    changes = {}
    for field, value in wanted.items():
        before = getattr(announcement, field)
        if before != value:
            changes[field] = {'before': _plain(before), 'after': _plain(value)}
            setattr(announcement, field, value)
    if not is_locked:
        _settle_draft_status(announcement, data.get('action'), changes)
    if 'expires_at' in changes or 'publish_at' in changes:
        problem = schedule_error(None if is_locked else announcement.publish_at, announcement.expires_at)
        if problem:
            raise ScheduleError(problem)
    if 'body' in changes:
        changes['body'] = {'changed': True}         # the text itself is not copied into the audit trail
    announcement.save()
    return changes


def _wanted_values(announcement: Announcement, data: dict, partial: bool) -> dict:
    wanted = {}
    for field, default in _PLAIN_FIELDS.items():
        if field in data:
            wanted[field] = data[field]
        elif not partial and field not in _REQUIRED_FIELDS:
            wanted[field] = default
    if 'visibility' in data:
        wanted['visibility'] = data['visibility']
        wanted['target_org_unit'] = data.get('target_org_unit')
        wanted['target_branch'] = data.get('target_branch')
    if 'publish_at' in data or not partial:
        wanted['publish_at'] = data.get('publish_at')
    return wanted


def _refuse_locked_changes(announcement: Announcement, wanted: dict, action: str | None) -> None:
    if action == 'draft':
        raise LifecycleError('A published announcement cannot go back to draft. Archive it instead.')
    for field in _AUDIENCE_FIELDS:
        if field in wanted and getattr(announcement, field) != wanted[field]:
            raise LifecycleError('The audience of a published announcement cannot be changed. Archive it and post a new one.')
    wanted.pop('publish_at', None)      # it has gone out already; its publish time is history


def _settle_draft_status(announcement: Announcement, action: str | None, changes: dict) -> None:
    becomes_draft = action == 'draft' or (announcement.status == Announcement.STATUS_SCHEDULED and announcement.publish_at is None)
    if becomes_draft and announcement.status != Announcement.STATUS_DRAFT:
        changes['status'] = {'before': announcement.status, 'after': Announcement.STATUS_DRAFT}
        announcement.status = Announcement.STATUS_DRAFT


def _plain(value):
    """A JSON-safe form of a field value for the audit log (related rows by id, times as ISO text)."""
    if hasattr(value, 'pk'):
        return str(value.pk)
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return value
