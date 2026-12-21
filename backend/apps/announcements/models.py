from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.storage import AuthenticatedImageKitStorage, announcement_attachment_upload_path


class Announcement(models.Model):
    # The stored value never changes once published (existing announcements keep it); only the label people read can be renamed.
    CATEGORY_GENERAL          = 'general'
    CATEGORY_POLICY           = 'policy'
    CATEGORY_EVENT            = 'event'
    CATEGORY_CELEBRATION      = 'celebration'
    CATEGORY_HOLIDAY          = 'holiday'
    CATEGORY_PAYROLL          = 'payroll'
    CATEGORY_URGENT           = 'urgent'
    CATEGORY_IMPORTANT_UPDATE = 'important_update'
    CATEGORY_EMERGENCY        = 'emergency'
    CATEGORY_CHOICES = [
        (CATEGORY_GENERAL,          'General Announcement'),
        (CATEGORY_POLICY,           'Company Policy'),
        (CATEGORY_EVENT,            'Company Event'),
        (CATEGORY_CELEBRATION,      'Celebration'),
        (CATEGORY_HOLIDAY,          'Holiday Notice'),
        (CATEGORY_PAYROLL,          'Payroll & Benefits'),
        (CATEGORY_URGENT,           'Urgent'),
        (CATEGORY_IMPORTANT_UPDATE, 'Important Update'),
        (CATEGORY_EMERGENCY,        'Emergency Notice'),
    ]

    # Lifecycle. A new announcement starts as a draft and reaches people only through services_publish.publish_announcement():
    # a future publish_at makes it scheduled (the beat task publishes it when due), otherwise it is published at once. Archived
    # announcements are hidden from employees but kept (published announcements are never deleted). "Expired" is not stored:
    # it is a published announcement whose expires_at has passed (see effective_status).
    STATUS_DRAFT     = 'draft'
    STATUS_SCHEDULED = 'scheduled'
    STATUS_PUBLISHED = 'published'
    STATUS_ARCHIVED  = 'archived'
    STATUS_EXPIRED   = 'expired'      # derived only, never stored
    STATUS_CHOICES = [
        (STATUS_DRAFT,     'Draft'),
        (STATUS_SCHEDULED, 'Scheduled'),
        (STATUS_PUBLISHED, 'Published'),
        (STATUS_ARCHIVED,  'Archived'),
    ]

    PRIORITY_NORMAL    = 'normal'
    PRIORITY_IMPORTANT = 'important'
    PRIORITY_URGENT    = 'urgent'
    PRIORITY_CHOICES = [
        (PRIORITY_NORMAL,    'Normal'),
        (PRIORITY_IMPORTANT, 'Important'),
        (PRIORITY_URGENT,    'Urgent'),
    ]

    VISIBILITY_ALL        = 'all'
    VISIBILITY_DEPARTMENT = 'department'
    VISIBILITY_BRANCH     = 'branch'
    VISIBILITY_CHOICES = [
        (VISIBILITY_ALL,        'All Employees'),
        (VISIBILITY_DEPARTMENT, 'By Department'),
        (VISIBILITY_BRANCH,     'By Branch'),
    ]

    title             = models.CharField(max_length=300)
    body              = models.TextField()
    category          = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    visibility        = models.CharField(max_length=20, choices=VISIBILITY_CHOICES, default=VISIBILITY_ALL)
    target_org_unit  = models.ForeignKey(
                            'accounts.OrgUnit',
                            on_delete=models.SET_NULL,
                            null=True, blank=True,
                            related_name='announcements',
                        )
    target_branch     = models.ForeignKey(
                            'branch.Branch',
                            on_delete=models.SET_NULL,
                            null=True, blank=True,
                            related_name='announcements',
                        )
    is_pinned         = models.BooleanField(default=False)
    send_email        = models.BooleanField(default=False)
    # External links shown with the announcement: [{"title": str, "url": "http(s)://..."}], validated on write
    # (apps.announcements.services_attachments.clean_links).
    # db_default keeps the column fillable by code that does not know about it (another branch running against the same database).
    links             = models.JSONField(default=list, db_default=[], blank=True)
    posted_by         = models.ForeignKey(
                            settings.AUTH_USER_MODEL,
                            on_delete=models.SET_NULL,
                            null=True, blank=True,
                            related_name='announcements',
                        )
    views_count       = models.PositiveIntegerField(default=0)
    status            = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    priority          = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default=PRIORITY_NORMAL)
    publish_at        = models.DateTimeField(null=True, blank=True)     # requested publish time; future = scheduled
    expires_at        = models.DateTimeField(null=True, blank=True)     # after this it is shown as Expired and hidden from employees
    published_at      = models.DateTimeField(null=True, blank=True)     # when it actually reached people
    published_by      = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    archived_at       = models.DateTimeField(null=True, blank=True)
    archived_by       = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    notify_in_app     = models.BooleanField(default=True)
    created_at        = models.DateTimeField(auto_now_add=True)
    updated_at        = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_announcements'
        ordering = ['-is_pinned', '-created_at']
        indexes = [
            # Phase 4: every list request sorts by this exact pair
            # (views.py's explicit .order_by('-is_pinned','-created_at')) —
            # neither column is indexed today, so the whole table is sorted
            # on every request as it grows.
            models.Index(fields=['is_pinned', 'created_at'], name='ann_pinned_created_idx'),
            # The feed filters on status + published_at; the beat task looks for scheduled rows whose publish_at is due.
            models.Index(fields=['status', 'published_at'], name='ann_status_published_idx'),
            models.Index(fields=['status', 'publish_at'], name='ann_status_publish_at_idx'),
        ]

    def __str__(self) -> str:
        return self.title

    def effective_status(self, now=None) -> str:
        """The status people see: a published announcement past its expiry reads as Expired."""
        if self.status == self.STATUS_PUBLISHED and self.expires_at is not None and self.expires_at <= (now or timezone.now()):
            return self.STATUS_EXPIRED
        return self.status


class AnnouncementRecipient(models.Model):
    """One person an announcement was published to, snapshotted at publish time (services_recipients.audience_users), plus
    whether they were notified in the app and when they read it. Read counts on the management list come from these rows.
    Someone in the audience who joined after publishing gets a row the first time they open it."""
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name='recipients')
    user         = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='announcement_receipts')
    notified_at  = models.DateTimeField(null=True, blank=True)
    read_at      = models.DateTimeField(null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table    = 'announcement_recipients'
        constraints = [models.UniqueConstraint(fields=['announcement', 'user'], name='ann_recipient_unique')]
        indexes     = [models.Index(fields=['user', 'read_at'], name='ann_recipient_user_read_idx')]

    def __str__(self) -> str:
        return f'{self.user_id} <- {self.announcement_id}'


class AnnouncementAttachment(models.Model):
    """An image or PDF attached to an announcement. The file lives in private storage; it is reached only through the authorized
    download endpoint or a short-lived signed URL, never a permanent public one."""
    TYPE_IMAGE    = 'image'
    TYPE_DOCUMENT = 'document'
    TYPE_CHOICES  = [(TYPE_IMAGE, 'Image'), (TYPE_DOCUMENT, 'Document')]

    id                = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    announcement      = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name='attachments')
    attachment_type   = models.CharField(max_length=10, choices=TYPE_CHOICES)
    file              = models.FileField(upload_to=announcement_attachment_upload_path, storage=AuthenticatedImageKitStorage(), max_length=255)
    original_filename = models.CharField(max_length=255)
    file_size         = models.PositiveIntegerField()
    content_type      = models.CharField(max_length=100)
    created_at        = models.DateTimeField(auto_now_add=True)
    updated_at        = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_announcement_attachments'
        ordering = ['created_at']
        indexes  = [models.Index(fields=['announcement', 'attachment_type'], name='ann_attach_ann_type_idx')]

    def __str__(self) -> str:
        return f'{self.original_filename} ({self.attachment_type}) → {self.announcement_id}'


class AnnouncementReaction(models.Model):
    announcement = models.ForeignKey(
                       Announcement,
                       on_delete=models.CASCADE,
                       related_name='reactions',
                   )
    user         = models.ForeignKey(
                       settings.AUTH_USER_MODEL,
                       on_delete=models.CASCADE,
                       related_name='announcement_reactions',
                   )
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table        = 'hrms_announcement_reactions'
        unique_together = ('announcement', 'user')

    def __str__(self) -> str:
        return f'{self.user_id} → {self.announcement_id}'

# Phase 8B Task D — audience rules + acknowledgement tracking (additive).
from apps.announcements.models_v2 import (  # noqa: E402,F401
    AnnouncementAudienceRule, AnnouncementAcknowledgement, AnnouncementSchedule, AnnouncementTranslation,
)
