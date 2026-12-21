"""GET /announcements/manage/ — the management list for people who post or edit announcements: every status, with recipient and
read counts, filterable by status (draft / scheduled / published / expired / archived), category, priority and text."""
from __future__ import annotations

import logging

from django.db.models import Count, Q, QuerySet
from django.utils import timezone
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import HasCompletedOnboardingStatus
from core.responses import success

from apps.announcements.models import Announcement
from apps.announcements.serializers_manage import AnnouncementManageSerializer
from apps.announcements.services_announcements_visibility import can_manage_announcements, manageable_announcements
from apps.announcements.services_feed import recipient_counts
from apps.announcements.services_list_options import MAX_SEARCH_LENGTH

logger = logging.getLogger(__name__)


class CanManageAnnouncements(BasePermission):
    """announcements.create or announcements.edit."""

    def has_permission(self, request, view) -> bool:
        return bool(request.user and request.user.is_authenticated and can_manage_announcements(request.user))


def status_q(status: str, now) -> Q | None:
    """The filter for one shown status. Expired is a published announcement past its expiry; Published excludes those."""
    not_expired = Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    return {
        Announcement.STATUS_DRAFT:     Q(status=Announcement.STATUS_DRAFT),
        Announcement.STATUS_SCHEDULED: Q(status=Announcement.STATUS_SCHEDULED),
        Announcement.STATUS_PUBLISHED: Q(status=Announcement.STATUS_PUBLISHED) & not_expired,
        Announcement.STATUS_EXPIRED:   Q(status=Announcement.STATUS_PUBLISHED, expires_at__lte=now),
        Announcement.STATUS_ARCHIVED:  Q(status=Announcement.STATUS_ARCHIVED),
    }.get(status)


def _status_counts(base: QuerySet, now) -> dict:
    shown = (Announcement.STATUS_DRAFT, Announcement.STATUS_SCHEDULED, Announcement.STATUS_PUBLISHED,
             Announcement.STATUS_EXPIRED, Announcement.STATUS_ARCHIVED)
    return base.aggregate(all=Count('id'), **{name: Count('id', filter=status_q(name, now)) for name in shown})


def _filtered(base: QuerySet, params, now) -> QuerySet:
    qs = base
    status_filter = status_q(params.get('status') or '', now)
    if status_filter is not None:
        qs = qs.filter(status_filter)
    if (category := params.get('category')) in dict(Announcement.CATEGORY_CHOICES):
        qs = qs.filter(category=category)
    if (priority := params.get('priority')) in dict(Announcement.PRIORITY_CHOICES):
        qs = qs.filter(priority=priority)
    if search := (params.get('search') or '').strip()[:MAX_SEARCH_LENGTH]:
        qs = qs.filter(Q(title__icontains=search) | Q(body__icontains=search))
    return qs


class AnnouncementManageListView(APIView):
    permission_classes = [IsAuthenticated, CanManageAnnouncements, HasCompletedOnboardingStatus]

    def get(self, request):
        now = timezone.now()
        base = manageable_announcements(request.user)
        qs = recipient_counts(_filtered(base, request.query_params, now)).select_related(
            'posted_by', 'published_by', 'target_org_unit', 'target_branch',
        ).order_by('-created_at', '-id')
        page_obj, paginator = paginate(qs, request, default_page_size=20, max_page_size=100, strict_pages=True)
        serializer = AnnouncementManageSerializer(page_obj.object_list, many=True, context={'request': request})
        data = paginated_data(paginator, page_obj, serializer.data)
        data['status_counts'] = _status_counts(base, now)
        return success('Announcements fetched.', data)
