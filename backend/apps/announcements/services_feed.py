"""The announcement feed as one person sees it: the shared queryset shape (counts, prefetches, read state) and reading.

Read state comes from AnnouncementRecipient rows. An announcement counts as unread for a person only when it was meant for them (its
audience includes them) and their recipient row has no read_at yet, or they have no row because they joined after it was published.
Editors also see announcements meant for other people; those are never "unread" for them, and reading one creates no recipient row,
so the management list's recipient and read counts stay about the actual audience.
"""
from __future__ import annotations

from django.db.models import BooleanField, Case, Count, Exists, OuterRef, Prefetch, Q, QuerySet, Value, When
from django.utils import timezone

from apps.announcements.models import Announcement, AnnouncementReaction, AnnouncementRecipient
from apps.announcements.services_announcements_visibility import audience_q, visible_announcements
from apps.announcements.services_publish import announcement_notifications

_TRUE_VALUES = {'1', 'true', 'yes'}


def wants_unread_only(params) -> bool:
    return str(params.get('unread') or '').lower() in _TRUE_VALUES


def annotate_read_state(queryset: QuerySet, user) -> QuerySet:
    """Adds has_read_flag (their recipient row has read_at) and in_audience_flag (the announcement is meant for them)."""
    read_rows = AnnouncementRecipient.objects.filter(announcement=OuterRef('pk'), user=user, read_at__isnull=False)
    return queryset.annotate(
        has_read_flag=Exists(read_rows),
        in_audience_flag=Case(When(audience_q(user), then=Value(True)), default=Value(False), output_field=BooleanField()),
    )


def only_unread(annotated: QuerySet) -> QuerySet:
    return annotated.filter(in_audience_flag=True, has_read_flag=False)


def decorate(queryset: QuerySet, user) -> QuerySet:
    """The list/detail shape: reaction count, the viewer's own reaction, attachments and read state, in a stable order.

    Meta.ordering alone isn't enough here: annotate() adds a GROUP BY, which makes Django treat the queryset as unordered unless
    order_by() is called explicitly, and pagination could then show duplicate or skipped rows."""
    return annotate_read_state(queryset, user).annotate(
        reaction_count=Count('reactions', distinct=True),
    ).order_by('-is_pinned', '-published_at', '-created_at', '-id').prefetch_related(
        'attachments',
        Prefetch('reactions', queryset=AnnouncementReaction.objects.filter(user=user), to_attr='_user_reactions'),
    ).select_related('posted_by', 'published_by', 'target_org_unit', 'target_branch')


def visible_feed(user) -> QuerySet:
    return decorate(visible_announcements(user), user)


def unread_count(user) -> int:
    return only_unread(annotate_read_state(visible_announcements(user), user)).count()


def is_read_by(announcement: Announcement, user) -> bool:
    """Read state for one announcement without the annotations (e.g. right after creating it)."""
    if AnnouncementRecipient.objects.filter(announcement=announcement, user=user, read_at__isnull=False).exists():
        return True
    return not Announcement.objects.filter(pk=announcement.pk).filter(audience_q(user)).exists()


def mark_read(announcement: Announcement, user) -> None:
    """Record that `user` opened the announcement and clear its bell item. Someone in the audience who has no recipient row yet
    (they joined after it was published) gets one now; someone outside the audience (an editor) gets none."""
    now = timezone.now()
    rows = AnnouncementRecipient.objects.filter(announcement=announcement, user=user)
    if not rows.filter(read_at__isnull=True).update(read_at=now) and not rows.exists():
        if Announcement.objects.filter(pk=announcement.pk).filter(audience_q(user)).exists():
            AnnouncementRecipient.objects.get_or_create(announcement=announcement, user=user, defaults={'read_at': now})
    announcement_notifications(announcement.id).filter(user=user, is_read=False).update(is_read=True)


def recipient_counts(queryset: QuerySet) -> QuerySet:
    """Adds recipients_total and recipients_read (one grouped query, no per-row lookups)."""
    return queryset.annotate(
        recipients_total=Count('recipients', distinct=True),
        recipients_read=Count('recipients', filter=Q(recipients__read_at__isnull=False), distinct=True),
    )
