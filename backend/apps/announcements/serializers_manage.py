"""One row of the announcement management list (GET /announcements/manage/): who it is for, where it is in its lifecycle, how many
people it reached and read it, and which actions the viewer may take on it."""
from __future__ import annotations

from rest_framework import serializers

from .models import Announcement
from .serializers import viewer_perms

_CHANGEABLE = (Announcement.STATUS_DRAFT, Announcement.STATUS_SCHEDULED)


class AnnouncementManageSerializer(serializers.ModelSerializer):
    status            = serializers.SerializerMethodField()
    audience_label    = serializers.SerializerMethodField()
    posted_by_name    = serializers.SerializerMethodField()
    published_by_name = serializers.SerializerMethodField()
    recipients        = serializers.SerializerMethodField()
    read              = serializers.SerializerMethodField()
    unread            = serializers.SerializerMethodField()
    can_edit          = serializers.SerializerMethodField()
    can_publish       = serializers.SerializerMethodField()
    can_archive       = serializers.SerializerMethodField()
    can_delete        = serializers.SerializerMethodField()

    class Meta:
        model  = Announcement
        fields = [
            'id', 'title', 'category', 'priority', 'status', 'visibility', 'audience_label',
            'target_org_unit', 'target_branch', 'is_pinned', 'posted_by_name', 'published_by_name',
            'publish_at', 'published_at', 'expires_at', 'archived_at', 'created_at', 'updated_at',
            'recipients', 'read', 'unread', 'can_edit', 'can_publish', 'can_archive', 'can_delete',
        ]

    def get_status(self, obj: Announcement) -> str:
        return obj.effective_status()

    def get_audience_label(self, obj: Announcement) -> str:
        if obj.visibility == Announcement.VISIBILITY_DEPARTMENT:
            return obj.target_org_unit.name if obj.target_org_unit_id else ''
        if obj.visibility == Announcement.VISIBILITY_BRANCH:
            return obj.target_branch.branch_name if obj.target_branch_id else ''
        return 'All Employees'

    def get_posted_by_name(self, obj: Announcement) -> str:
        return obj.posted_by.full_name if obj.posted_by_id else ''

    def get_published_by_name(self, obj: Announcement) -> str:
        return obj.published_by.full_name if obj.published_by_id else ''

    # recipients_total / recipients_read are annotated by services_feed.recipient_counts (one grouped query for the page).
    def get_recipients(self, obj: Announcement) -> int:
        return getattr(obj, 'recipients_total', 0)

    def get_read(self, obj: Announcement) -> int:
        return getattr(obj, 'recipients_read', 0)

    def get_unread(self, obj: Announcement) -> int:
        return max(0, self.get_recipients(obj) - self.get_read(obj))

    def _owns(self, obj: Announcement) -> bool:
        perms = viewer_perms(self.context)
        return perms['settings'] or obj.posted_by_id == perms['user_id']

    def get_can_edit(self, obj: Announcement) -> bool:
        return viewer_perms(self.context)['edit'] and self._owns(obj)

    def get_can_publish(self, obj: Announcement) -> bool:
        return obj.status in _CHANGEABLE and viewer_perms(self.context)['create'] and self._owns(obj)

    def get_can_archive(self, obj: Announcement) -> bool:
        return obj.status == Announcement.STATUS_PUBLISHED and viewer_perms(self.context)['edit'] and self._owns(obj)

    def get_can_delete(self, obj: Announcement) -> bool:
        return obj.status in _CHANGEABLE and viewer_perms(self.context)['delete'] and self._owns(obj)
