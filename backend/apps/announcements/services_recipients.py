"""Who an announcement is published to: one resolver shared by the in-app notifications, the recipient snapshot and the e-mail.

There used to be three copies of this rule (the post_save notification signal, the e-mail task and the v2 helpers), and they had
drifted: the signal notified people who had left onboarding half-way, and none of them knew about accounts an admin had switched
off. The v2 helpers in services_announcements_v2 are left as they are (they are only used for their own parity checks).

Eligible = still employed (is_active), allowed to sign in (login_disabled is False) and an Active employee by the directory's rule
(User.onboarded_q(): onboarding complete and account activated). The audience then narrows that set:
  all        -> everyone eligible
  department -> current members of the target org unit or any unit under it
  branch     -> people whose branch is the target branch
"""
from __future__ import annotations

from django.db.models import QuerySet

from apps.announcements.models import Announcement


def eligible_users() -> QuerySet:
    from apps.accounts.models import User

    return User.objects.filter(is_active=True, login_disabled=False).filter(User.onboarded_q())


def audience_users(announcement: Announcement) -> QuerySet:
    """Every eligible person in the announcement's audience (a queryset of users, unordered)."""
    users = eligible_users()
    if announcement.visibility == Announcement.VISIBILITY_ALL:
        return users
    if announcement.visibility == Announcement.VISIBILITY_DEPARTMENT and announcement.target_org_unit_id:
        from apps.accounts.services_approval import filter_users_by_org_unit

        return filter_users_by_org_unit(users, announcement.target_org_unit)
    if announcement.visibility == Announcement.VISIBILITY_BRANCH and announcement.target_branch_id:
        return users.filter(branch=announcement.target_branch.branch_name)
    return users.none()      # a department/branch announcement whose target was removed reaches nobody


def email_recipients(announcement: Announcement) -> list[str]:
    """Addresses for the announcement e-mail. Once published, the people it was published to (the snapshot) who are still
    eligible; before that (or for an announcement published before recipients were recorded), the live audience."""
    snapshot = announcement.recipients.values('user_id')
    users = eligible_users().filter(id__in=snapshot) if announcement.recipients.exists() else audience_users(announcement)
    return list(users.exclude(email='').values_list('email', flat=True))
