"""Which announcements a person may see: one rule, shared by the Announcements page, reactions, reads, attachment downloads, the
dashboard cards and global search.

Before this, the page and the reaction endpoint each carried their own copy of the filter, and the dashboard card carried none (it
showed the newest announcement in the whole table to everyone), so the card could show another branch's announcement and hide the
one that was actually posted for the viewer.

Two sets:
  visible_announcements(user)    the feed: only live announcements (published, published_at reached, not expired), for everyone,
                                 including announcement editors (they see every audience, but drafts, scheduled, expired and
                                 archived ones never appear in the feed).
  manageable_announcements(user) the management list and the edit screen: every status. Editors (announcements.edit) see all of
                                 them; people who may only post (announcements.create) see their own posts plus the live feed.
"""
from __future__ import annotations

from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.announcements.models import Announcement
from core.permissions import has_perm


def live_q(now=None) -> Q:
    now = now or timezone.now()
    return (
        Q(status=Announcement.STATUS_PUBLISHED, published_at__lte=now)
        & (Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    )


def audience_q(user) -> Q:
    """Announcements whose audience includes `user`: company-wide ones, ones for a department (an org unit they sit in or under)
    and ones for their branch. The same people services_recipients.audience_users() resolves from the other side."""
    from apps.accounts.services_approval import resolve_employee_org_unit_chain

    return (
        Q(visibility=Announcement.VISIBILITY_ALL)
        | Q(visibility=Announcement.VISIBILITY_DEPARTMENT, target_org_unit_id__in=resolve_employee_org_unit_chain(user))
        | Q(visibility=Announcement.VISIBILITY_BRANCH, target_branch__branch_name=user.branch)
    )


def visible_announcements(user) -> 'QuerySet[Announcement]':
    """Live announcements `user` may read. Ordering is the model's: pinned first, then newest first."""
    live = Announcement.objects.filter(live_q())
    if has_perm(user, 'announcements.edit'):
        return live
    return live.filter(audience_q(user))


def can_manage_announcements(user) -> bool:
    return has_perm(user, 'announcements.create') or has_perm(user, 'announcements.edit')


def manageable_announcements(user) -> 'QuerySet[Announcement]':
    """Announcements `user` may see in the management list (any status)."""
    if has_perm(user, 'announcements.edit'):
        return Announcement.objects.all()
    if has_perm(user, 'announcements.create'):
        return Announcement.objects.filter(Q(posted_by=user) | Q(pk__in=visible_announcements(user).values('pk')))
    return Announcement.objects.none()


def owns_or_administers(user, announcement: Announcement) -> bool:
    """The object rule for changing an announcement: its author, or someone who administers Settings (settings.edit)."""
    return announcement.posted_by_id == user.id or has_perm(user, 'settings.edit')
