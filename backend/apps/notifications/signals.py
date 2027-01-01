import logging

from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from core.date_utils import format_date_display
from apps.notifications.leave_wording import decided_by, forwarded_to
from apps.notifications.manager_notices import deciders, inform_managers

logger = logging.getLogger(__name__)

_LEAVE_LABELS = {
    'casual':    'Casual Leave',
    'earned':    'Earned Leave',
    'sick':      'Sick Leave',
    'lwp':       'Leave Without Pay',
    'maternity': 'Maternity Leave',
    'paternity': 'Paternity Leave',
}


def _leave_display(leave_type: str) -> str:
    return _LEAVE_LABELS.get(leave_type, leave_type.replace('_', ' ').title())


# Maps a Notification.module value to the NotificationSettings category it's
# gated by, when the recipient is the subject of the event (e.g. their own
# leave request). Approver-facing notifications ("this needs your approval")
# pass category='approval' explicitly at the call site instead, since the
# same module/notification_type is reused for both the subject and the
# approver today.
_MODULE_DEFAULT_CATEGORY = {
    'leave':          'leave',
    'attendance':     'attendance',
    'regularization': 'attendance',
    'permission':     'attendance',
    'expense':        'expense',
    'separation':     'separation',
    'timesheet':      'attendance',
}


def _category_enabled(user, category: str | None) -> bool:
    """True if `user` has this notification category enabled. Categories with
    no mapping (e.g. birthday, promotion, announcement) are never gated —
    they fall through as always-enabled. A user with no NotificationSettings
    row yet also defaults to enabled, matching the model's field defaults."""
    if not category:
        return True
    try:
        from .models import NotificationSettings
        field = f'is_{category}_enabled'
        settings_row = NotificationSettings.objects.filter(user=user).only(field).first()
        if settings_row is None:
            return True
        return getattr(settings_row, field)
    except Exception:
        return True


def _category_enabled_user_ids(user_ids: list, category: str) -> list:
    """Bulk version of _category_enabled for a broadcast notification (e.g.
    a new Document Center upload going to many users at once) — one query
    instead of one per recipient. Same "no row = enabled" default as the
    single-user check above."""
    try:
        from .models import NotificationSettings
        field = f'is_{category}_enabled'
        disabled_ids = set(
            NotificationSettings.objects
            .filter(user_id__in=user_ids, **{field: False})
            .values_list('user_id', flat=True)
        )
        return [uid for uid in user_ids if uid not in disabled_ids]
    except Exception:
        return user_ids


def _notify(user, title: str, message: str, notification_type: str,
            module: str, reference_id: str = '', created_by=None,
            category: str | None = None, for_approver: bool = False) -> None:
    """Create a single Notification row. Swallows all exceptions so a notification
    failure never breaks the business transaction that triggered it."""
    if not user or user.login_disabled:   # a disabled account gets nothing: there is nobody to read or act on it
        return
    category = category or _MODULE_DEFAULT_CATEGORY.get(module)
    if not _category_enabled(user, category):
        return
    try:
        from .models import Notification
        notification = Notification.objects.create(
            user=user, title=title, message=message,
            notification_type=notification_type, module=module,
            reference_id=reference_id, created_by=created_by,
            # A notice in the 'approval' category, or one sent on purpose to someone who must act on it, opens the approvals screen.
            is_for_approver=for_approver or category == 'approval',
        )
        _push_live(notification)   # the phone push is queued by the post_save receiver below, so every creator gets it
    except Exception:
        logger.exception('Failed to create notification for user %s', getattr(user, 'id', None))


def queue_phone_pushes(notifications) -> None:
    """Queue a phone push for each notice once the surrounding transaction commits. Best effort: a down broker only means the
    phone shows the notice in its in-app list instead of as a banner.

    Single saves reach this through the post_save receiver below. Code that creates notices in bulk (`bulk_create` sends no
    post_save) must call it itself after the insert. Notification ids are client-side uuids, so they are known before the insert;
    a row that was not stored (ignore_conflicts) simply finds nothing to send."""
    from apps.notifications.tasks import send_phone_push_task

    notification_ids = [str(notification.pk) for notification in notifications]
    if not notification_ids:
        return

    def _dispatch():
        for notification_id in notification_ids:
            try:
                send_phone_push_task.apply_async(args=[notification_id], retry=False, ignore_result=True)
            except Exception as exc:
                logger.warning('Could not queue the phone push for a notification: %s', type(exc).__name__)
                return   # the broker is down: do not try every remaining recipient

    transaction.on_commit(_dispatch)


def _queue_phone_push(notification) -> None:
    queue_phone_pushes([notification])


@receiver(post_save, sender='notifications.Notification')
def _push_new_notification_to_phone(sender, instance, created, raw=False, **kwargs):
    """Every notice created one at a time reaches the phone, whichever feature created it (not only `_notify`)."""
    if created and not raw:
        _queue_phone_push(instance)


def _push_live(notification) -> None:
    """
    Push the just-created notification over WebSocket to any open tab for
    this user (apps.notifications.consumers.NotificationConsumer). Best
    effort only — the DB row above is the source of truth; a dead channel
    layer or no open socket just means the 60s poll fallback picks it up.
    """
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer

        from core.notification_groups import notification_group_name

        from .serializers import NotificationSerializer

        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        async_to_sync(channel_layer.group_send)(
            notification_group_name(notification.user_id),
            {'type': 'notification.push', 'notification': NotificationSerializer(notification).data},
        )
    except Exception:
        logger.warning('Live notification push failed for user %s', notification.user_id)


def _company_name() -> str:
    try:
        from apps.accounts.models import Company
        company = Company.objects.first()
        return company.company_name if company else ''
    except Exception:
        return ''


def _send_leave_email(user, template_name: str, context: dict) -> None:
    """
    Fire-and-forget leave lifecycle email, sent alongside the in-app
    Notification above. Queued to Celery (via transaction.on_commit) rather
    than sent inline — a failed/slow email must never break the leave save
    transaction. Queuing failure is logged, not raised, for the same reason.
    """
    if not user or user.login_disabled or not getattr(user, 'email', ''):
        return
    from apps.notifications.tasks import send_lifecycle_email_task

    def _dispatch(user_id=user.id, tpl=template_name, ctx=dict(context)):
        try:
            # retry=False + ignore_result=True — bounds broker/backend
            # retries so a down Redis can't block this request; see the
            # referral-submission dispatch in recruitment/views.py.
            send_lifecycle_email_task.apply_async(
                args=[user_id, tpl, ctx], retry=False, ignore_result=True,
            )
        except Exception as exc:
            logger.error(
                'Failed to queue leave email "%s" for user %s: %s',
                tpl, user_id, exc, exc_info=True,
            )

    transaction.on_commit(_dispatch)


def _send_lifecycle_email(user, template_name: str, context: dict) -> None:
    """Generic fire-and-forget lifecycle email (same queueing as _send_leave_email) for events outside the leave /
    separation flows, e.g. Face ID registration review. template_name must already exist as an EmailTemplate row."""
    _send_leave_email(user, template_name, context)


# ─── Leave Request ─────────────────────────────────────────────────────────────

@receiver(pre_save, sender='hrms.LeaveRequest')
def _capture_leave_status(sender, instance, **kwargs):
    instance._old_status = None
    if instance.pk:
        try:
            instance._old_status = (
                sender.objects.values_list('status', flat=True).get(pk=instance.pk)
            )
        except sender.DoesNotExist:
            pass


@receiver(post_save, sender='hrms.LeaveRequest')
def _on_leave_save(sender, instance, created, **kwargs):
    employee = instance.employee
    label    = _leave_display(instance.leave_type)
    ref_id   = str(instance.id)
    start    = instance.start_date.strftime('%d %b')
    end      = instance.end_date.strftime('%d %b')

    if created:
        _notify(employee, 'Leave Request Submitted',
                f'Your {label} request has been submitted successfully.',
                'leave_applied', 'leave', ref_id, employee)
        _send_leave_email(employee, 'leave_request_submitted', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'total_days':    str(instance.total_days),
            'reason':        instance.reason,
        })
        approvers = deciders(instance)
        for approver in approvers:
            _notify(approver, 'New Leave Request',
                    f'{employee.full_name} has submitted a {label} request from {start} to {end}.',
                    'leave_applied', 'leave', ref_id, employee, category='approval')
            _send_leave_email(approver, 'leave_request_pending_approval', {
                'approver_name': approver.full_name or approver.email,
                'employee_name': employee.full_name or employee.email,
                'leave_type':    label,
                'start_date':    start,
                'end_date':      end,
                'total_days':    str(instance.total_days),
                'reason':        instance.reason,
            })
        inform_managers(
            employee, 'Leave Applied in Your Team', f'{employee.full_name} applied for {label} from {start} to {end}.',
            'leave_applied', 'leave', told=tuple(approvers),
        )
        return

    old_status = getattr(instance, '_old_status', None)
    if old_status == instance.status:
        return
    _dispatch_leave_status(instance, employee, label, ref_id, old_status, instance.status)


def _inform_leave_decision(instance, employee, label: str, outcome: str, decider) -> None:
    """The employee's managers hear how the request ended; whoever decided it knows already."""
    dates = f"{instance.start_date.strftime('%d %b')} to {instance.end_date.strftime('%d %b')}"
    inform_managers(
        employee, f'Leave {outcome.title()} in Your Team', f"{employee.full_name}'s {label} from {dates} was {outcome}.",
        'leave_applied', 'leave', told=(decider,),
    )


def _dispatch_leave_status(instance, employee, label, ref_id, old_st, new_st):
    start = instance.start_date.strftime('%d %b')
    end   = instance.end_date.strftime('%d %b')

    if old_st == 'pending' and new_st == 'l2_pending':
        next_approver = forwarded_to(employee, instance.l2_approver)
        _notify(employee, 'Leave Forwarded',
                f'Your {label} request has been forwarded to {next_approver} for approval.',
                'leave_manager_approved', 'leave', ref_id)
        if next_approver == 'HR':   # this e-mail's wording says "forwarded to HR"
            _send_leave_email(employee, 'leave_forwarded_to_hr', {
                'employee_name': employee.full_name or employee.email,
                'approver_name': decided_by(employee, instance.l1_approver)[0],
                'leave_type':    label,
                'start_date':    start,
                'end_date':      end,
            })
        if instance.l2_approver:
            _notify(instance.l2_approver, 'Leave Awaiting Approval',
                    f'Leave request of {employee.full_name} is awaiting your approval.',
                    'leave_manager_approved', 'leave', ref_id, category='approval')
            _send_leave_email(instance.l2_approver, 'leave_request_pending_approval', {
                'approver_name': instance.l2_approver.full_name or instance.l2_approver.email,
                'employee_name': employee.full_name or employee.email,
                'leave_type':    label,
                'start_date':    start,
                'end_date':      end,
                'total_days':    str(instance.total_days),
                'reason':        instance.reason,
            })

    elif old_st == 'pending' and new_st == 'approved':
        _inform_leave_decision(instance, employee, label, 'approved', instance.l1_approver)
        name, role = decided_by(employee, instance.l1_approver)
        _notify(employee, 'Leave Approved',
                f'Your {label} request has been approved by {name} ({role}).',
                'leave_manager_approved', 'leave', ref_id)
        _send_leave_email(employee, 'leave_approved', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'total_days':    str(instance.total_days),
            'approver_name': name,
            'approver_role': role,
        })

    elif old_st == 'pending' and new_st == 'rejected':
        _inform_leave_decision(instance, employee, label, 'rejected', instance.l1_approver)
        name, role = decided_by(employee, instance.l1_approver)
        _notify(employee, 'Leave Rejected',
                f'Your {label} request has been rejected by {name} ({role}).',
                'leave_manager_rejected', 'leave', ref_id)
        _send_leave_email(employee, 'leave_rejected', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'approver_name': name,
            'approver_role': role,
            'remarks':       instance.l1_remarks or '—',
        })

    elif old_st == 'l2_pending' and new_st == 'approved':
        _inform_leave_decision(instance, employee, label, 'approved', instance.l2_approver)
        name, role = decided_by(employee, instance.l2_approver)
        _notify(employee, 'Leave Approved',
                f'Your {label} request has been approved by {name} ({role}).',
                'leave_hr_approved', 'leave', ref_id)
        _send_leave_email(employee, 'leave_approved', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'total_days':    str(instance.total_days),
            'approver_name': name,
            'approver_role': role,
        })

    elif old_st == 'l2_pending' and new_st == 'rejected':
        _inform_leave_decision(instance, employee, label, 'rejected', instance.l2_approver)
        name, role = decided_by(employee, instance.l2_approver)
        _notify(employee, 'Leave Rejected',
                f'Your {label} request has been rejected by {name} ({role}).',
                'leave_hr_rejected', 'leave', ref_id)
        _send_leave_email(employee, 'leave_rejected', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'approver_name': name,
            'approver_role': role,
            'remarks':       instance.l2_remarks or '—',
        })

    elif new_st == 'cancelled':
        _inform_leave_decision(instance, employee, label, 'cancelled', None)
        _notify(employee, 'Leave Cancelled',
                f'Your {label} request has been cancelled.',
                'leave_cancelled', 'leave', ref_id)
        _send_leave_email(employee, 'leave_cancelled', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
        })


# ─── Attendance Correction (Regularization) ────────────────────────────────────

@receiver(pre_save, sender='attendance.AttendanceCorrection')
def _capture_correction_status(sender, instance, **kwargs):
    instance._old_status = None
    if instance.pk:
        try:
            instance._old_status = (
                sender.objects.values_list('status', flat=True).get(pk=instance.pk)
            )
        except sender.DoesNotExist:
            pass


@receiver(post_save, sender='attendance.AttendanceCorrection')
def _on_correction_save(sender, instance, created, **kwargs):
    employee = instance.employee
    ref_id   = str(instance.id)

    if created:
        _notify(employee, 'Regularization Submitted',
                'Your attendance regularization request has been submitted.',
                'regularization', 'attendance', ref_id, employee)
        approvers = deciders(instance)
        for approver in approvers:
            _notify(approver, 'Regularization Request Pending',
                    f'Attendance regularization request from {employee.full_name} is pending approval.',
                    'regularization', 'attendance', ref_id, category='approval')
        inform_managers(
            employee, 'Regularization Requested in Your Team', f'{employee.full_name} asked for an attendance regularization.',
            'regularization', 'attendance', told=tuple(approvers), is_emailed=False,
        )
        return

    old_status = getattr(instance, '_old_status', None)
    if old_status == instance.status:
        return

    if instance.status == 'l2_pending':
        for approver in deciders(instance):
            _notify(approver, 'Regularization Request Pending',
                    f'Attendance regularization request from {employee.full_name} is pending approval.',
                    'regularization', 'attendance', ref_id, category='approval')
    elif instance.status == 'approved':
        _notify(employee, 'Regularization Approved',
                'Your attendance regularization request has been approved.',
                'regularization', 'attendance', ref_id)
    elif instance.status == 'rejected':
        _notify(employee, 'Regularization Rejected',
                'Your attendance regularization request has been rejected.',
                'regularization', 'attendance', ref_id)


# ─── Announcements ─────────────────────────────────────────────────────────────
# No signal here any more. Announcements are created as drafts and notify people only when they are published, through
# apps.announcements.services_publish.publish_announcement() (one notification per recipient, never twice, pushed on commit).
# A post_save broadcast notified everyone the moment a row was saved, drafts included, and duplicated on retries.


# ─── Promotion ──────────────────────────────────────────────────────────────────

@receiver(post_save, sender='accounts.PromotionRecord')
def _on_promotion_record_created(sender, instance, created, **kwargs):
    if not created or instance.previous_designation == instance.new_designation:
        # Role-only changes (no designation change) aren't a "promotion" in
        # the sense this notification is about — only notify when the
        # designation itself actually moved.
        return

    effective = format_date_display(instance.effective_date)
    message = f'Congratulations! You have been promoted to {instance.new_designation}. Your new designation is effective from {effective}.'
    if instance.remarks:
        message += f' {instance.remarks}'

    # Deferred to transaction.on_commit: PromotionRecord.objects.create()
    # runs inside EmployeeDetailView.put()'s own transaction.atomic() block —
    # queuing the notification only after that transaction actually commits
    # means a promotion that later rolls back (for any reason) can never
    # have already notified the employee about a change that didn't happen.
    employee, promoted_by = instance.employee, instance.promoted_by
    reference_id = str(instance.id)

    def _send():
        # _notify() already swallows its own exceptions internally — this
        # extra try/except is defense-in-depth so that even a broken/mocked
        # notification path can never surface past the promotion transaction,
        # which has already committed successfully by the time this runs.
        try:
            _notify(
                employee, 'Congratulations on Your Promotion!', message,
                'promotion', 'promotion', reference_id, promoted_by,
            )
            inform_managers(
                employee, 'Promotion in Your Team', f'{employee.full_name} is promoted to {instance.new_designation}, effective {effective}.',
                'promotion', 'promotion', told=(promoted_by,),
            )
        except Exception:
            logger.exception('Failed to send promotion notification for employee %s', employee.id)

    transaction.on_commit(_send)


# ─── Expense ────────────────────────────────────────────────────────────────────

def _resolve_expense_approver(employee):
    """One specific person to ping about a new expense, mirroring the priority
    apps.hrms.views.expenses._can_access_expense already uses to decide who
    may act on it: the dotted-line manager, the reporting manager, then assigned HR — but only
    if that specific person actually holds expenses.approve, since
    can_manage_team/HR-assignment alone don't imply approval rights (see that
    view's own ExpenseListCreateView.get scoping). Returns None rather than
    guessing when neither resolves, same as leave's l1_approver-less case."""
    from apps.accounts.services_manager_line import first_approver
    from core.permissions import has_perm
    manager = first_approver(employee, 'expense')
    if manager is not None:
        return manager
    hr = employee.hr
    if hr and has_perm(hr, 'expenses.approve'):
        return hr
    return None


@receiver(pre_save, sender='hrms.Expense')
def _capture_expense_status(sender, instance, **kwargs):
    instance._old_status = None
    if instance.pk:
        try:
            instance._old_status = (
                sender.objects.values_list('status', flat=True).get(pk=instance.pk)
            )
        except sender.DoesNotExist:
            pass


@receiver(post_save, sender='hrms.Expense')
def _on_expense_save(sender, instance, created, **kwargs):
    employee = instance.employee
    ref_id   = str(instance.id)

    if created:
        _notify(employee, 'Expense Submitted',
                f'Your expense "{instance.title}" has been submitted for approval.',
                'expense_submitted', 'expense', ref_id, employee)
        approver = _resolve_expense_approver(employee)
        if approver:
            _notify(approver, 'New Expense Pending Approval',
                    f'{employee.full_name} submitted an expense — "{instance.title}".',
                    'expense_submitted', 'expense', ref_id, employee, category='approval')
        return

    old_status = getattr(instance, '_old_status', None)
    if old_status == instance.status:
        return
    if instance.status == 'approved':
        _notify(employee, 'Expense Approved',
                f'Your expense "{instance.title}" has been approved.',
                'expense_status', 'expense', ref_id)
    elif instance.status == 'rejected':
        _notify(employee, 'Expense Rejected',
                f'Your expense "{instance.title}" has been rejected.',
                'expense_status', 'expense', ref_id)


# ─── Separation ─────────────────────────────────────────────────────────────────

def _send_separation_email(user, template_name: str, context: dict) -> None:
    """
    Fire-and-forget separation lifecycle email, sent alongside the in-app
    Notification above. Queued to Celery (via transaction.on_commit) rather
    than sent inline — a failed/slow email must never break the separation
    save transaction. Queuing failure is logged, not raised, for the same
    reason. Mirrors _send_leave_email above.
    """
    if not user or not getattr(user, 'email', ''):
        return
    from apps.notifications.tasks import send_lifecycle_email_task

    def _dispatch(user_id=user.id, tpl=template_name, ctx=dict(context)):
        try:
            send_lifecycle_email_task.apply_async(
                args=[user_id, tpl, ctx], retry=False, ignore_result=True,
            )
        except Exception as exc:
            logger.error(
                'Failed to queue separation email "%s" for user %s: %s',
                tpl, user_id, exc, exc_info=True,
            )

    transaction.on_commit(_dispatch)


@receiver(pre_save, sender='hrms.SeparationRequest')
def _capture_separation_status(sender, instance, **kwargs):
    instance._old_status = None
    if instance.pk:
        try:
            instance._old_status = (
                sender.objects.values_list('status', flat=True).get(pk=instance.pk)
            )
        except sender.DoesNotExist:
            pass


@receiver(post_save, sender='hrms.SeparationRequest')
def _on_separation_save(sender, instance, created, **kwargs):
    if created:
        # The approval chain (instance.approval_stages) is bulk_created right
        # after SeparationRequest.objects.create() in the same atomic block
        # (see SeparationRequestListCreateView.post) — querying it now, before
        # that block commits, would always find zero stages. Deferred to
        # on_commit, same reasoning as the PromotionRecord notification above.
        transaction.on_commit(lambda pk=instance.pk: _notify_separation_created(pk))
        return

    old_status = getattr(instance, '_old_status', None)
    if old_status == instance.status:
        return
    _dispatch_separation_status(instance, instance.employee, str(instance.id), instance.status)


def _notify_separation_created(sep_request_id) -> None:
    from apps.hrms.models import SeparationRequest
    try:
        sep_request = (
            SeparationRequest.objects
            .select_related('employee')
            .prefetch_related('approval_stages')
            .get(pk=sep_request_id)
        )
    except SeparationRequest.DoesNotExist:
        return
    employee, ref_id = sep_request.employee, str(sep_request.id)
    _notify(employee, 'Separation Request Submitted',
            'Your separation request has been submitted successfully.',
            'separation_submitted', 'separation', ref_id, employee)
    _send_separation_email(employee, 'separation_request_submitted', {
        'employee_name':      employee.full_name or employee.email,
        'separation_type':    sep_request.get_separation_type_display(),
        'reason':             sep_request.get_reason_display(),
        'last_working_day':   format_date_display(sep_request.proposed_last_working_day),
        'notice_period_days': str(sep_request.notice_period_days),
    })
    first_stage = sep_request.approval_stages.order_by('sequence').first()
    if first_stage and first_stage.approver:
        _notify(first_stage.approver, 'Separation Request Pending Your Approval',
                f'{employee.full_name}’s separation request needs your approval.',
                'separation_submitted', 'separation', ref_id, employee, category='approval')
        _send_separation_email(first_stage.approver, 'separation_request_pending_approval', {
            'approver_name':     first_stage.approver.full_name or first_stage.approver.email,
            'employee_name':     employee.full_name or employee.email,
            'separation_type':   sep_request.get_separation_type_display(),
            'reason':            sep_request.get_reason_display(),
            'last_working_day':  format_date_display(sep_request.proposed_last_working_day),
            'stage_name':        first_stage.get_stage_display(),
        })
    inform_managers(
        employee, 'Separation Requested in Your Team',
        f'{employee.full_name} asked to leave. Proposed last working day: {format_date_display(sep_request.proposed_last_working_day)}.',
        'separation_submitted', 'separation', told=(first_stage.approver if first_stage else None,),
    )


def _dispatch_separation_status(instance, employee, ref_id, new_status) -> None:
    from apps.hrms.models import (
        APPROVAL_APPROVED, APPROVAL_PENDING, APPROVAL_REJECTED,
        SEP_APPROVED, SEP_REJECTED, SEP_STAGE2_PENDING,
    )

    # The stage that was just actioned (approved/rejected) — carries the
    # approver and remarks needed for the email, neither of which live on
    # the SeparationRequest itself.
    last_stage = instance.approval_stages.filter(
        status__in=[APPROVAL_APPROVED, APPROVAL_REJECTED],
    ).order_by('-actioned_at').first()
    approver_name = last_stage.approver.full_name if last_stage and last_stage.approver else 'Approver'
    stage_name    = last_stage.get_stage_display() if last_stage else ''

    if new_status == SEP_STAGE2_PENDING:
        _notify(employee, 'Separation Request — Stage Approved',
                'Your separation request has moved to the next approval stage.',
                'separation_status', 'separation', ref_id)
        next_stage = instance.approval_stages.filter(status=APPROVAL_PENDING).order_by('sequence').first()
        _send_separation_email(employee, 'separation_stage_approved', {
            'employee_name':   employee.full_name or employee.email,
            'approver_name':   approver_name,
            'stage_name':      stage_name,
            'next_stage_name': next_stage.get_stage_display() if next_stage else '',
        })
        if next_stage and next_stage.approver:
            _notify(next_stage.approver, 'Separation Request Pending Your Approval',
                    f'{employee.full_name}’s separation request needs your approval.',
                    'separation_status', 'separation', ref_id, employee, category='approval')
            _send_separation_email(next_stage.approver, 'separation_request_pending_approval', {
                'approver_name':    next_stage.approver.full_name or next_stage.approver.email,
                'employee_name':    employee.full_name or employee.email,
                'separation_type':  instance.get_separation_type_display(),
                'reason':           instance.get_reason_display(),
                'last_working_day': format_date_display(instance.proposed_last_working_day),
                'stage_name':       next_stage.get_stage_display(),
            })
    elif new_status == SEP_APPROVED:
        _notify(employee, 'Separation Request Approved',
                'Your separation request has been fully approved.',
                'separation_status', 'separation', ref_id)
        _send_separation_email(employee, 'separation_approved', {
            'employee_name':    employee.full_name or employee.email,
            'separation_type':  instance.get_separation_type_display(),
            'last_working_day': format_date_display(instance.proposed_last_working_day),
        })
        inform_managers(
            employee, 'Separation Approved in Your Team',
            f"{employee.full_name}'s separation is approved. Last working day: {format_date_display(instance.proposed_last_working_day)}.",
            'separation_status', 'separation', told=(last_stage.approver if last_stage else None,),
        )
    elif new_status == SEP_REJECTED:
        _notify(employee, 'Separation Request Rejected',
                'Your separation request has been rejected.',
                'separation_status', 'separation', ref_id)
        _send_separation_email(employee, 'separation_rejected', {
            'employee_name': employee.full_name or employee.email,
            'approver_name': approver_name,
            'stage_name':    stage_name,
            'remarks':       (last_stage.remarks if last_stage else '') or '—',
        })


# ─── Employee Confirmation ──────────────────────────────────────────────────────

@receiver(post_save, sender='accounts.User')
def _on_employee_confirmed(sender, instance, created, update_fields, **kwargs):
    """"Perform an action" modal's Confirmation action flips
    employment_status straight on the User row (EmployeeConfirmView.post) —
    no dated history model of its own, unlike Promotion/Separation, so this
    is the only hook point available. Narrowed to the exact update_fields
    that view saves, so no other User.save() call anywhere (profile edits,
    login timestamps, etc.) accidentally fires this."""
    if created or not update_fields:
        return
    if set(update_fields) != {'employment_status', 'confirmation_date', 'updated_at'}:
        return
    if instance.employment_status != 'confirmed':
        return
    effective = format_date_display(instance.confirmation_date) if instance.confirmation_date else ''
    _notify(
        instance, 'You Have Been Confirmed!',
        f'Your employment has been confirmed, effective {effective}.' if effective
        else 'Your employment has been confirmed.',
        'employee_confirmed', 'confirmation', str(instance.id),
    )
    inform_managers(
        instance, 'Employment Confirmed in Your Team',
        f"{instance.full_name}'s employment is confirmed{f', effective {effective}' if effective else ''}.",
        'employee_confirmed', 'confirmation',
    )


# ─── Salary / Pay Change ────────────────────────────────────────────────────────

@receiver(post_save, sender='payroll.EmployeeSalaryConfig')
def _on_salary_config_created(sender, instance, created, **kwargs):
    """"Perform an action" modal's Pay change action assigns a new active
    EmployeeSalaryConfig row (EmployeeSalaryConfigListView.post) rather than
    editing one in place — every new row here is a real compensation change
    worth notifying the employee about."""
    # A record added for an earlier period is not the employee's new salary, so "your CTC has been updated" would be wrong.
    if not created or not instance.is_active:
        return
    _notify(
        instance.employee, 'Compensation Updated',
        f'Your annual CTC has been updated to ₹{instance.annual_ctc:,.0f}, '
        f'effective {format_date_display(instance.effective_from)}.',
        'salary_updated', 'payroll', str(instance.id),
    )


# ─── Document Center ────────────────────────────────────────────────────────────

@receiver(post_save, sender='accounts.Document')
def _on_document_save(sender, instance, created, **kwargs):
    """Broadcasts a new Document Center upload — same shape as the
    announcement broadcast in apps.announcements.services_publish, but gated by is_document_enabled since,
    unlike an announcement, a document upload is exactly the kind of
    notification the settings page already promises users control over."""
    if not created:
        return
    from apps.accounts.models import User
    from .models import Notification

    users = User.objects.filter(is_active=True, login_disabled=False)
    if instance.branch_id:
        users = users.filter(branch=instance.branch.branch_name)
    user_ids = _category_enabled_user_ids(list(users.values_list('id', flat=True)), 'document')

    notifications = [
        Notification(
            user_id=uid,
            title='New Document Available',
            message=f'"{instance.title}" was added to the Document Center.',
            notification_type='document_uploaded',
            module='documents',
            reference_id=str(instance.id),
            created_by=instance.uploaded_by,
        )
        for uid in user_ids
    ]
    Notification.objects.bulk_create(notifications, ignore_conflicts=True)
    queue_phone_pushes(notifications)
    for notification in notifications:
        _push_live(notification)


# ─── HR Help tickets ────────────────────────────────────────────────────────────

@receiver(post_save, sender='hrms.HRHelpRequest')
def _on_hr_help_request_created(sender, instance, created, **kwargs):
    """Tells the HR side (hr_help.respond holders, superusers and settings.edit holders — the same people who see the queue)
    that a ticket was raised, with a link to the HR Help queue. The employee is never notified about their own ticket."""
    if not created:
        return
    ticket_id = instance.pk
    transaction.on_commit(lambda: _notify_hr_help_request(ticket_id))


def _notify_hr_help_request(ticket_id) -> None:
    from django.db.models import Q

    from apps.accounts.models import User
    from apps.hrms.models import HRHelpRequest
    from core.access import users_with_permission

    try:
        ticket = HRHelpRequest.objects.select_related('submitted_by').get(pk=ticket_id)
        recipients = (
            User.objects.filter(is_active=True, login_disabled=False)
            .filter(users_with_permission('hr_help.respond') | users_with_permission('settings.edit') | Q(is_superuser=True))
            .exclude(pk=ticket.submitted_by_id)
            .distinct()
        )
        sender_name = ticket.submitted_by.full_name or ticket.submitted_by.email
        for recipient in recipients:
            _notify(recipient, f'New HR Help request: {ticket.get_topic_display()}',
                    f'{sender_name} raised an HR Help request. Open the HR Help queue to review it.',
                    'hr_help_request', 'system', 'hr-help', ticket.submitted_by)
    except Exception:
        logger.exception('Failed to notify HR about HR Help request %s', ticket_id)
