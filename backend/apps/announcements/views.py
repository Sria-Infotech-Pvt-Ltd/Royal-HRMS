from __future__ import annotations

import logging

from django.core.paginator import Paginator
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.views import APIView

from core.permissions import HasCompletedOnboardingStatus
from core.permissions import has_perm as _has_perm
from core.responses import error, success

from apps.announcements.models import Announcement, AnnouncementReaction
from apps.announcements.serializers import AnnouncementSerializer
from apps.announcements.services_announcements_visibility import (
    manageable_announcements, owns_or_administers, visible_announcements,
)
from apps.announcements.services_feed import (
    annotate_read_state, decorate, mark_read, only_unread, visible_feed, wants_unread_only,
)
from apps.announcements.services_list_options import apply_list_options
from apps.announcements.views_lifecycle import AnnouncementChangeMixin, AnnouncementCreateMixin

logger = logging.getLogger(__name__)


# ─── Permission ───────────────────────────────────────────────────────────────

class CanPostAnnouncement(BasePermission):
    """
    Safe methods: any authenticated user.
    Write methods: gated by the announcements.create/edit/delete codenames —
    NOT a hardcoded role set, so this always matches whatever Roles &
    Permissions actually grants (today: hr_admin, system_admin only).
    Object-level edit/delete: the author, or a Settings administrator (settings.edit).
    """

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        if view.__class__.__name__ == 'AnnouncementListCreateView':
            return _has_perm(request.user, 'announcements.create')
        if request.method == 'DELETE':
            return _has_perm(request.user, 'announcements.delete')
        return _has_perm(request.user, 'announcements.edit')

    def has_object_permission(self, request, view, obj) -> bool:
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        return owns_or_administers(request.user, obj)


# ─── Views ────────────────────────────────────────────────────────────────────

class AnnouncementListCreateView(AnnouncementCreateMixin, APIView):
    """GET: the feed (live announcements this person may see). POST (AnnouncementCreateMixin): create a draft, publish or schedule."""
    permission_classes = [IsAuthenticated, CanPostAnnouncement, HasCompletedOnboardingStatus]
    parser_classes     = [JSONParser, MultiPartParser, FormParser]

    def get(self, request):
        qs = visible_feed(request.user)

        # ── Filters ───────────────────────────────────────────────────────────
        if category := request.query_params.get('category'):
            if category in dict(Announcement.CATEGORY_CHOICES):
                qs = qs.filter(category=category)
        if wants_unread_only(request.query_params):          # ?unread=1: only what this person has not read yet
            qs = only_unread(qs)
        # Optional: ?search=<text in title or body>, ?pinned=1, ?sort=newest|oldest|reactions|views (pinned posts always stay on top).
        qs = apply_list_options(qs, request.query_params)

        # ── Stats (computed on the un-paginated, un-filtered feed) ────────────
        base_qs     = visible_announcements(request.user)
        total_count = base_qs.count()
        pinned_count = base_qs.filter(is_pinned=True).count()
        total_views = base_qs.aggregate(v=Sum('views_count'))['v'] or 0
        total_reactions = AnnouncementReaction.objects.filter(announcement__in=base_qs).count()

        # ── Pagination ────────────────────────────────────────────────────────
        try:
            page_num  = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 10))))
        except (ValueError, TypeError):
            page_num, page_size = 1, 10

        paginator   = Paginator(qs, page_size)
        page_obj    = paginator.get_page(page_num)

        serializer  = AnnouncementSerializer(
            page_obj.object_list, many=True, context={'request': request}
        )

        return success('Announcements fetched.', {
            'count':           total_count,
            'filtered_count':  paginator.count,   # how many match the category / search / pinned / unread options (count above is the whole feed)
            'page':            page_obj.number,
            'page_size':       page_size,
            'total_pages':     paginator.num_pages,
            'pinned_count':    pinned_count,
            'unread_count':    only_unread(annotate_read_state(base_qs, request.user)).count(),
            'total_reactions': total_reactions,
            'total_views':     total_views,
            'results':         serializer.data,
        })


class AnnouncementDetailView(AnnouncementChangeMixin, APIView):
    """GET: one announcement. Readers get live ones in their audience; people who manage announcements also get drafts, scheduled,
    expired and archived ones. PUT/PATCH/DELETE: AnnouncementChangeMixin."""
    permission_classes = [IsAuthenticated, CanPostAnnouncement, HasCompletedOnboardingStatus]
    parser_classes     = [JSONParser, MultiPartParser, FormParser]

    def get(self, request, pk: int):
        ann = visible_feed(request.user).filter(pk=pk).first()
        if ann is None:
            ann = get_object_or_404(decorate(manageable_announcements(request.user), request.user), pk=pk)
            return success('Announcement fetched.', AnnouncementSerializer(ann, context={'request': request}).data)
        # Opening a live announcement counts a view (not the author's own) and marks it read for this person.
        if ann.posted_by_id != request.user.id:
            Announcement.objects.filter(pk=pk).update(views_count=F('views_count') + 1)
            ann.views_count += 1
        mark_read(ann, request.user)
        ann.has_read_flag = True
        return success('Announcement fetched.', AnnouncementSerializer(ann, context={'request': request}).data)


class AnnouncementReactView(APIView):
    """Toggle a like reaction on an announcement. One reaction per user."""
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, pk: int):
        announcement = get_object_or_404(visible_announcements(request.user), pk=pk)

        reaction, created = AnnouncementReaction.objects.get_or_create(
            announcement=announcement,
            user=request.user,
        )
        if not created:
            reaction.delete()
            has_reacted = False
        else:
            has_reacted = True

        reactions_count = announcement.reactions.count()
        return success('Reaction updated.', {
            'has_reacted':    has_reacted,
            'reactions_count': reactions_count,
        })


class AnnouncementViewTrackView(APIView):
    """Count a view of an announcement the person opened, and mark it read. Only for announcements they may see."""
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, pk: int):
        announcement = visible_announcements(request.user).filter(pk=pk).first()
        if announcement is None:
            return error('Announcement not found.', http_status=status.HTTP_404_NOT_FOUND)
        # Only count views from non-authors; silently skip if user is the author
        Announcement.objects.filter(pk=pk).exclude(
            posted_by=request.user
        ).update(views_count=F('views_count') + 1)
        mark_read(announcement, request.user)
        return success('View recorded.')
