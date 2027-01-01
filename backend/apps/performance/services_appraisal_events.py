"""Activity history, audit trail and notifications for appraisal steps.

Every step adds one ReviewEvent (who, what, when, remarks, the stage before and after, and the ratings as they stood) and
one AuditLog row; nothing earlier is edited, so ratings that are later re-entered or adjusted stay on record.
Notifications go through the app's existing in-app notification helper.
"""
import logging

from core.access import employee_in_scope, is_full_access, users_with_permission

from apps.performance.models import ReviewEvent

logger = logging.getLogger(__name__)

NOTIFICATION_TYPE = 'appraisal'
NOTIFICATION_MODULE = 'performance'


class StageError(str):
    """A step refused because the appraisal is not at the stage it needs (the API answers 409 Conflict); a plain str
    message is an input problem (400)."""


_SNAPSHOT_FIELDS = (
    'self_rating', 'self_score', 'manager_rating', 'manager_score', 'final_rating', 'final_score',
    'recommend_increment', 'proposed_increment_percent', 'proposed_increment_amount', 'recommend_promotion',
    'proposed_designation', 'recommend_pip', 'hr_increment_percent', 'hr_increment_amount', 'hr_recommend_promotion',
    'hr_proposed_designation', 'increment_decision', 'approved_increment_percent', 'approved_increment_amount',
    'promotion_decision', 'approved_designation',
)


def _plain(value):
    return str(value) if value is not None and not isinstance(value, (bool, int, str)) else value


def snapshot(review) -> dict:
    return {name: _plain(getattr(review, name)) for name in _SNAPSHOT_FIELDS}


def record_event(review, action: str, actor, *, remarks: str = '', from_status: str = '', internal: bool = False):
    """Add the history row and the audit row for one step. `from_status` is the stage before the step."""
    from apps.accounts.models import AuditLog

    event = ReviewEvent.objects.create(
        review=review, action=action, actor=actor if getattr(actor, 'pk', None) else None, remarks=remarks,
        from_status=from_status, to_status=review.status, snapshot=snapshot(review), is_internal=internal,
    )
    AuditLog.objects.create(
        user=event.actor, action=f'appraisal_{action}', module='performance', object_id=str(review.pk),
        changes={'from_status': from_status, 'to_status': review.status, 'remarks': remarks, 'ratings': event.snapshot},
    )
    return event


def finish_step(review, actor, action: str, from_status: str, *, remarks: str = '', internal: bool = False):
    """Re-derive the stage after a step changed the review's milestones, save, and record the step."""
    review.recompute_status()
    review.save()
    return record_event(review, action, actor, remarks=remarks, from_status=from_status, internal=internal)


def notify(user, title: str, message: str, review, actor=None, *, for_approver: bool = False) -> None:
    if user is None or getattr(user, 'pk', None) is None:
        return
    from apps.notifications.signals import _notify

    _notify(user, title, message, NOTIFICATION_TYPE, NOTIFICATION_MODULE, reference_id=str(review.pk),
            created_by=actor if getattr(actor, 'pk', None) else None, for_approver=for_approver)


def _holders(codename: str, review, exclude: set) -> list:
    from apps.accounts.models import User

    people = User.objects.filter(users_with_permission(codename), is_active=True, login_disabled=False).exclude(pk__in=exclude).distinct()
    return [person for person in people if is_full_access(person) or employee_in_scope(person, review.employee)]


def notify_holders(codename: str, review, title: str, message: str, actor=None) -> None:
    """Tell everyone who holds `codename` and may act on this employee (never the employee or the actor)."""
    exclude = {review.employee_id, getattr(actor, 'pk', None)}
    for person in _holders(codename, review, exclude):
        notify(person, title, message, review, actor, for_approver=True)


def reviewer_of(review):
    from apps.accounts.services_reporting_line import resolve_manager
    return review.manager or resolve_manager(review.employee)
