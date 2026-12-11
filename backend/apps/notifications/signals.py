import logging

from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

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
    'payroll':        'payroll',
    'documents':      'document',
    'facial_recognition': 'attendance',
}


# Categories a user cannot switch off: requests waiting for their approval
# must always reach them (in-app and email).
MANDATORY_CATEGORIES = frozenset({'approval'})


def _category_enabled(user, category: str | None) -> bool:
    """True if `user` has this notification category enabled. Categories with
    no mapping (e.g. birthday, promotion, announcement) are never gated —
    they fall through as always-enabled. A user with no NotificationSettings
    row yet also defaults to enabled, matching the model's field defaults.
    Mandatory categories (approval) are always enabled."""
    if not category or category in MANDATORY_CATEGORIES:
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
    if category in MANDATORY_CATEGORIES:
        return list(user_ids)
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
            category: str | None = None) -> None:
    """Create a single Notification row. Swallows all exceptions so a notification
    failure never breaks the business transaction that triggered it."""
    if not user:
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
        )
        _push_live(notification)
    except Exception:
        logger.exception('Failed to create notification for user %s', getattr(user, 'id', None))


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


_EMAIL_CATEGORY_PREFIXES = (
    ('leave_', 'leave'), ('regularization_', 'attendance'), ('late_justification_', 'attendance'),
    ('face_registration_', 'attendance'), ('expense_', 'expense'), ('separation_', 'separation'),
    ('payslip_', 'payroll'),
)


def email_category(template_name: str) -> str | None:
    """The notification category an email belongs to, so the user's preference
    applies to email as well as in-app. Pending-approval emails are 'approval'
    (mandatory). None = never gated (e.g. security: password reset)."""
    if 'pending_approval' in template_name:
        return 'approval'
    for prefix, category in _EMAIL_CATEGORY_PREFIXES:
        if template_name.startswith(prefix):
            return category
    return None


def _send_lifecycle_email(user, template_name: str, context: dict, category: str | None = None) -> None:
    """
    Fire-and-forget lifecycle email (leave, separation, expense, ... — any
    event whose email should track its in-app Notification 1:1), sent
    alongside the in-app Notification above. Queued to Celery (via
    transaction.on_commit) rather than sent inline — a failed/slow email
    must never break the triggering save's own transaction. Queuing
    failure is logged, not raised, for the same reason. template_name must
    already exist as an EmailTemplate row (see the relevant app's
    seed_*_email_templates migration) — send_lifecycle_email_task logs and
    swallows a missing/inactive template rather than raising into Celery.
    """
    if not user or not getattr(user, 'email', ''):
        return
    # Same preference as the in-app notification (Settings → Notifications).
    if not _category_enabled(user, category or email_category(template_name)):
        return
    from django.db import connection
    from apps.notifications.tasks import send_lifecycle_email_task

    def _dispatch(user_id=user.id, tpl=template_name, ctx=dict(context), schema_name=connection.schema_name):
        try:
            # retry=False + ignore_result=True — bounds broker/backend
            # retries so a down Redis can't block this request; see the
            # referral-submission dispatch in recruitment/views.py.
            send_lifecycle_email_task.apply_async(
                args=[schema_name, user_id, tpl, ctx], retry=False, ignore_result=True,
            )
        except Exception as exc:
            logger.error(
                'Failed to queue lifecycle email "%s" for user %s: %s',
                tpl, user_id, exc, exc_info=True,
            )

    transaction.on_commit(_dispatch)


# ─── Leave Request ─────────────────────────────────────────────────────────────

@receiver(pre_save, sender='hrms.LeaveRequest')
def _capture_leave_status(sender, instance, **kwargs):
    instance._old_status = None
    instance._old_cancellation = ''
    if instance.pk:
        try:
            instance._old_status, instance._old_cancellation = (
                sender.objects.values_list('status', 'cancellation_status').get(pk=instance.pk)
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
        _send_lifecycle_email(employee, 'leave_request_submitted', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'total_days':    str(instance.total_days),
            'reason':        instance.reason,
        })
        # L1 approver if assigned, or L2 when manager submits (goes straight to
        # l2_pending) — or, with no HR assigned, the HR who can act (fallback).
        if instance.l1_approver:
            approvers = [instance.l1_approver]
        elif instance.status == 'l2_pending':
            approvers = _leave_hr_approvers(instance)
        else:
            approvers = []
        from apps.approvals.services import with_delegates
        for approver in with_delegates(approvers, 'leave'):
            _notify(approver, 'New Leave Request',
                    f'{employee.full_name} has submitted a {label} request from {start} to {end}.',
                    'leave_applied', 'leave', ref_id, employee, category='approval')
            _send_lifecycle_email(approver, 'leave_request_pending_approval', {
                'approver_name': approver.full_name or approver.email,
                'employee_name': employee.full_name or employee.email,
                'leave_type':    label,
                'start_date':    start,
                'end_date':      end,
                'total_days':    str(instance.total_days),
                'reason':        instance.reason,
            })
        return

    old_cancel = getattr(instance, '_old_cancellation', '') or ''
    if old_cancel != (instance.cancellation_status or ''):
        _dispatch_cancellation(instance, employee, label, ref_id, old_cancel)

    old_status = getattr(instance, '_old_status', None)
    if old_status == instance.status:
        return
    _dispatch_leave_status(instance, employee, label, ref_id, old_status, instance.status)


def _dispatch_cancellation(instance, employee, label, ref_id, old_cancel):
    """Cancellation of an approved leave: requested → decider(s); rejected → employee.
    (Approved ends in status 'cancelled', handled by _dispatch_leave_status.)"""
    start, end = instance.start_date.strftime('%d %b'), instance.end_date.strftime('%d %b')
    if instance.cancellation_status == 'requested':
        _notify(employee, 'Leave Cancellation Requested',
                f'Your request to cancel your {label} ({start} – {end}) is waiting for approval.',
                'leave_cancellation', 'leave', ref_id, employee)
        from apps.approvals.services import with_delegates
        from apps.hrms.views.leave_cancellation import decision_stage
        deciders = ([instance.l1_approver] if instance.l1_approver else []) if decision_stage(instance) == 'l1' \
            else _leave_hr_approvers(instance)
        for u in with_delegates(deciders, 'leave'):
            _notify(u, 'Leave Cancellation Pending',
                    f'{employee.full_name} asked to cancel their approved {label} ({start} – {end}): '
                    f'{instance.cancellation_reason}', 'leave_cancellation', 'leave', ref_id, employee,
                    category='approval')
    elif instance.cancellation_status == 'rejected' and old_cancel == 'requested':
        _notify(employee, 'Leave Cancellation Rejected',
                f'Your request to cancel your {label} ({start} – {end}) was rejected: {instance.cancellation_remarks}. '
                'The leave stays approved.', 'leave_cancellation', 'leave', ref_id)


def _leave_hr_approvers(instance) -> list:
    """HR stage: the assigned L2, else the HR who can act on it (apps.notifications.recipients)."""
    if instance.l2_approver:
        return [instance.l2_approver]
    from .recipients import fallback_hr_approvers
    return fallback_hr_approvers(instance.employee, 'leave.approve')


def _attendance_hr_approvers(instance) -> list:
    """Attendance HR stage: the assigned L2, else HR staff who can act on it."""
    if instance.l2_approver:
        return [instance.l2_approver]
    from .recipients import fallback_hr_approvers
    return fallback_hr_approvers(instance.employee, 'attendance.create', staff_only=True)


def _dispatch_leave_status(instance, employee, label, ref_id, old_st, new_st):
    start = instance.start_date.strftime('%d %b')
    end   = instance.end_date.strftime('%d %b')

    if old_st == 'pending' and new_st == 'l2_pending':
        approver_name = instance.l1_approver.full_name if instance.l1_approver else 'Manager'
        _notify(employee, 'Leave Forwarded to HR',
                f'Your {label} request has been forwarded to HR for approval.',
                'leave_manager_approved', 'leave', ref_id)
        _send_lifecycle_email(employee, 'leave_forwarded_to_hr', {
            'employee_name': employee.full_name or employee.email,
            'approver_name': approver_name,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
        })
        from apps.approvals.services import with_delegates
        for hr_approver in with_delegates(_leave_hr_approvers(instance), 'leave'):
            _notify(hr_approver, 'Leave Awaiting Approval',
                    f'Leave request of {employee.full_name} is awaiting your approval.',
                    'leave_manager_approved', 'leave', ref_id, category='approval')
            _send_lifecycle_email(hr_approver, 'leave_request_pending_approval', {
                'approver_name': hr_approver.full_name or hr_approver.email,
                'employee_name': employee.full_name or employee.email,
                'leave_type':    label,
                'start_date':    start,
                'end_date':      end,
                'total_days':    str(instance.total_days),
                'reason':        instance.reason,
            })

    elif old_st == 'pending' and new_st == 'approved':
        name = instance.l1_approver.full_name if instance.l1_approver else 'Manager'
        _notify(employee, 'Leave Approved',
                f'Your {label} request has been approved by {name}.',
                'leave_manager_approved', 'leave', ref_id)
        _send_lifecycle_email(employee, 'leave_approved', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'total_days':    str(instance.total_days),
            'approver_name': name,
            'approver_role': 'Manager',
        })

    elif old_st == 'pending' and new_st == 'rejected':
        name = instance.l1_approver.full_name if instance.l1_approver else 'Manager'
        _notify(employee, 'Leave Rejected',
                f'Your {label} request has been rejected by {name} (Reporting Manager).',
                'leave_manager_rejected', 'leave', ref_id)
        _send_lifecycle_email(employee, 'leave_rejected', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'approver_name': name,
            'approver_role': 'Manager',
            'remarks':       instance.l1_remarks or '—',
        })

    elif old_st == 'l2_pending' and new_st == 'approved':
        name = instance.l2_approver.full_name if instance.l2_approver else 'HR'
        _notify(employee, 'Leave Approved',
                f'Your {label} request has been approved by {name} (HR).',
                'leave_hr_approved', 'leave', ref_id)
        _send_lifecycle_email(employee, 'leave_approved', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'total_days':    str(instance.total_days),
            'approver_name': name,
            'approver_role': 'HR',
        })

    elif old_st == 'l2_pending' and new_st == 'rejected':
        name = instance.l2_approver.full_name if instance.l2_approver else 'HR'
        _notify(employee, 'Leave Rejected',
                f'Your {label} request has been rejected by {name} (HR).',
                'leave_hr_rejected', 'leave', ref_id)
        _send_lifecycle_email(employee, 'leave_rejected', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
            'approver_name': name,
            'approver_role': 'HR',
            'remarks':       instance.l2_remarks or '—',
        })

    elif new_st == 'cancelled':
        approved_before = old_st == 'approved'
        _notify(employee, 'Leave Cancellation Approved' if approved_before else 'Leave Cancelled',
                (f'Your approved {label} ({start} – {end}) has been cancelled and the days returned to your balance.'
                 if approved_before else f'Your {label} request has been cancelled.'),
                'leave_cancelled', 'leave', ref_id)
        _send_lifecycle_email(employee, 'leave_cancelled', {
            'employee_name': employee.full_name or employee.email,
            'leave_type':    label,
            'start_date':    start,
            'end_date':      end,
        })


# ─── Leave balance changes ─────────────────────────────────────────────────────

def _days(value) -> str:
    v = float(value)
    return f'{v:g}'


@receiver(post_save, sender='hrms.LeaveCreditTransaction')
def _on_leave_credit_transaction(sender, instance, created, **kwargs):
    """Every recorded balance change — manual adjustment, monthly credit,
    reversal, monthly expiry — tells the employee."""
    if not created:
        return
    label = _leave_display(instance.leave_type)
    amount = float(instance.amount)
    month = ''
    if instance.month:
        import calendar
        month = f' for {calendar.month_name[instance.month]} {instance.year}'
    kind = instance.txn_type
    if kind == 'monthly_credit':
        msg = f'{_days(abs(amount))} day(s) of {label} {"credited" if amount >= 0 else "removed"}{month}.'
    elif kind == 'monthly_expiry':
        msg = f'{_days(abs(amount))} unused day(s) of {label}{month} expired.'
    elif kind == 'reversal':
        msg = f'A {label} balance change was reversed ({"+" if amount >= 0 else ""}{_days(amount)} day(s)).'
    else:
        msg = f'Your {label} balance was adjusted by {"+" if amount >= 0 else ""}{_days(amount)} day(s).'
    notify_leave_balance_change(instance.employee, f'{msg} New balance: {_days(instance.total_after)} day(s).',
                                str(instance.pk))


def notify_leave_balance_change(employee, message: str, reference_id: str = '') -> None:
    """In-app 'Leave Balance Updated' (leave category — follows the employee's preference)."""
    _notify(employee, 'Leave Balance Updated', message, 'leave_balance', 'leave', reference_id)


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
    if getattr(instance, 'kind', 'punch') == 'late_justification':
        _on_late_justification_save(instance, created)
        return
    employee = instance.employee
    ref_id   = str(instance.id)
    employee_name = employee.full_name or employee.email
    corr_date = instance.date.strftime('%d %b %Y')

    if created:
        _notify(employee, 'Regularization Submitted',
                'Your attendance regularization request has been submitted.',
                'regularization', 'attendance', ref_id, employee)
        _send_lifecycle_email(employee, 'regularization_submitted', {
            'employee_name': employee_name,
            'date':          corr_date,
            'reason':        instance.get_reason_display(),
        })

        # Whoever acts first: the L1 manager, or (manager's own request / no
        # manager) the HR stage — not HR while the manager still has to act.
        _notify_regularization_approvers(instance, employee_name, corr_date, ref_id)
        return

    old_status = getattr(instance, '_old_status', None)
    if old_status == instance.status:
        return

    if old_status == 'pending' and instance.status == 'l2_pending':
        _notify(employee, 'Regularization Forwarded to HR',
                'Your manager approved your attendance regularization request. It is now with HR.',
                'regularization', 'attendance', ref_id)
        _notify_regularization_approvers(instance, employee_name, corr_date, ref_id)
    elif instance.status == 'approved':
        _notify(employee, 'Regularization Approved',
                'Your attendance regularization request has been approved.',
                'regularization', 'attendance', ref_id)
        _send_lifecycle_email(employee, 'regularization_approved', {
            'employee_name': employee_name, 'date': corr_date,
        })
    elif instance.status == 'rejected':
        _notify(employee, 'Regularization Rejected',
                'Your attendance regularization request has been rejected.',
                'regularization', 'attendance', ref_id)
        _send_lifecycle_email(employee, 'regularization_rejected', {
            'employee_name': employee_name, 'date': corr_date,
        })


def _notify_regularization_approvers(instance, employee_name, corr_date, ref_id) -> None:
    if instance.status == 'pending':
        approvers = [instance.l1_approver] if instance.l1_approver else []
    elif instance.status == 'l2_pending':
        approvers = _attendance_hr_approvers(instance)
    else:
        approvers = []
    from apps.approvals.services import with_delegates
    for approver in with_delegates(approvers, 'attendance'):
        _notify(approver, 'Regularization Request Pending',
                f'Attendance regularization request from {instance.employee.full_name} is pending your approval.',
                'regularization', 'attendance', ref_id, category='approval')
        _send_lifecycle_email(approver, 'regularization_pending_approval', {
            'approver_name': approver.full_name or approver.email,
            'employee_name': employee_name,
            'date':          corr_date,
            'reason':        instance.get_reason_display(),
        })


def _late_approver(instance):
    """Who acts next on a late-arrival justification: the L1 manager while
    pending, else the assigned HR (or the employee's HR)."""
    if instance.status == 'pending':
        return instance.l1_approver
    return instance.l2_approver or getattr(instance.employee, 'hr', None)


# Approver-facing late-arrival notifications use the 'regularization' module:
# the bell opens Approvals → Team Approvals with the request's review (Approve /
# Reject) instead of the approver's own My Attendance page.
_LATE_APPROVER_MODULE = 'regularization'


def _late_hr_approvers(instance) -> list:
    """Late-arrival HR stage: the assigned L2 approver; with none configured, the
    Branch Admin(s) of the employee's branch; only when the branch has no
    Branch Admin, the existing attendance HR fallback."""
    if instance.l2_approver:
        return [instance.l2_approver]
    employee = instance.employee
    branch = (getattr(employee, 'branch', '') or '').strip()
    if branch:
        from django.contrib.auth import get_user_model
        from .recipients import MAX_RECIPIENTS
        admins = list(get_user_model().objects
                      .filter(is_active=True, branch__iexact=branch, role__can_manage_branch=True)
                      .exclude(pk=employee.pk).select_related('role')[:MAX_RECIPIENTS])
        if admins:
            return admins
    return _attendance_hr_approvers(instance)


def _late_approvers(instance) -> list:
    """Who acts next: the L1 approver while pending, else the HR stage."""
    if instance.status == 'pending':
        return [instance.l1_approver] if instance.l1_approver else []
    return _late_hr_approvers(instance)


def _late_clock_in_summary(instance) -> str:
    """'clocked in at 07:25 (shift 07:00–17:00) — 25 min late, 15 min beyond the 10-min grace'."""
    from apps.attendance.services_late_justification import late_details
    record = instance.attendance_record
    if record is None:
        from apps.attendance.models import AttendanceRecord
        record = AttendanceRecord.objects.filter(employee=instance.employee, date=instance.date).first()
    d = late_details(instance.employee, record)
    if not d:
        return 'clocked in late'
    return (f'clocked in at {d["clock_in"]} (shift {d["shift_start"]}–{d["shift_end"]}) — '
            f'{d["late_by_label"]} late, {d["beyond_grace_label"]} beyond the {d["grace_minutes"]}-min grace')


def notify_late_explanation_added(instance) -> None:
    """The employee added an explanation to an automatic late clock-in request."""
    employee = instance.employee
    day = instance.date.strftime('%d %b %Y')
    from apps.approvals.services import with_delegates
    for approver in with_delegates(_late_approvers(instance), 'attendance'):
        _notify(approver, 'Late Clock-in — Explanation Added',
                f'{employee.full_name} ({employee.employee_id or "—"}) added an explanation for the late '
                f'clock-in on {day} ({instance.get_reason_display()}) — awaiting your review.',
                'regularization', _LATE_APPROVER_MODULE, str(instance.id), category='approval')


def _on_late_justification_save(instance, created):
    """Late-arrival justification lifecycle (AttendanceCorrection, kind=late_justification).
    Medical proof is never attached to any notification or email."""
    from apps.attendance.services_late_justification import closed_automatically, is_auto_raised
    employee = instance.employee
    ref_id = str(instance.id)
    employee_name = employee.full_name or employee.email
    day = instance.date.strftime('%d %b %Y')
    reason = instance.get_reason_display() or 'Not provided'
    old_status = None if created else getattr(instance, '_old_status', None)
    if not created and old_status == instance.status:
        return
    auto = is_auto_raised(instance)

    def notify_approver():
        from apps.approvals.services import with_delegates
        for approver in with_delegates(_late_approvers(instance), 'attendance'):
            if auto and not instance.reason:
                # Raised on the late Clock In itself — no explanation yet.
                _notify(approver, 'Late Clock-in Approval Required',
                        f'{employee.full_name} ({employee.employee_id or "—"}, {employee.branch or "—"}) '
                        f'{_late_clock_in_summary(instance)} on {day}. Approve or reject the late mark.',
                        'regularization', _LATE_APPROVER_MODULE, ref_id, category='approval')
                continue
            _notify(approver, 'Late Arrival Justification Pending',
                    f'{employee.full_name} ({employee.employee_id or "—"}) explained a late arrival on {day} '
                    f'({reason}) — awaiting your review.',
                    'regularization', _LATE_APPROVER_MODULE, ref_id, category='approval')
            _send_lifecycle_email(approver, 'late_justification_pending_approval', {
                'approver_name': approver.full_name or approver.email, 'employee_name': employee_name,
                'date': day, 'reason': reason,
            })

    if created and auto:
        _notify(employee, 'Late Clock-in Sent for Approval',
                f'You {_late_clock_in_summary(instance)} on {day}. It has been sent for approval — you can add '
                f'an explanation from My Attendance. The day stays a late mark unless it is approved.',
                'regularization', 'attendance', ref_id)
        notify_approver()
        return

    if created or old_status == 'resubmit' and instance.status in ('pending', 'l2_pending'):
        again = not created
        _notify(employee, 'Late Arrival Justification ' + ('Resubmitted' if again else 'Submitted'),
                f'Your late arrival justification for {day} has been {"resubmitted" if again else "submitted"}.',
                'regularization', 'attendance', ref_id, employee)
        _send_lifecycle_email(employee, 'late_justification_submitted', {
            'employee_name': employee_name, 'date': day, 'reason': reason,
        })
        notify_approver()
        return

    remarks = (instance.l2_remarks if instance.l2_status else instance.l1_remarks) or ''
    if instance.status == 'l2_pending' and old_status == 'pending':
        _notify(employee, 'Late Arrival Justification — Manager Approved',
                f'Your manager approved your late arrival justification for {day}. It is now with HR.',
                'regularization', 'attendance', ref_id)
        notify_approver()
    elif instance.status == 'approved':
        _notify(employee, 'Late Arrival Excused',
                f'Your late arrival on {day} has been excused.', 'regularization', 'attendance', ref_id)
        _send_lifecycle_email(employee, 'late_justification_approved', {'employee_name': employee_name, 'date': day})
    elif instance.status == 'rejected' and closed_automatically(instance):
        _notify(employee, 'Late Clock-in Request Closed',
                f'Your late clock-in request for {day} was closed: the day is no longer marked late.',
                'regularization', 'attendance', ref_id)
    elif instance.status == 'rejected':
        _notify(employee, 'Late Arrival Justification Rejected',
                f'Your late arrival justification for {day} was rejected: {remarks}',
                'regularization', 'attendance', ref_id)
        _send_lifecycle_email(employee, 'late_justification_rejected', {
            'employee_name': employee_name, 'date': day, 'remarks': remarks,
        })
    elif instance.status == 'resubmit':
        _notify(employee, 'Late Arrival Justification — Resubmission Required',
                f'Please resubmit your late arrival justification for {day}: {remarks}',
                'regularization', 'attendance', ref_id)
        _send_lifecycle_email(employee, 'late_justification_resubmission_required', {
            'employee_name': employee_name, 'date': day, 'remarks': remarks,
        })


# ─── Announcements ─────────────────────────────────────────────────────────────

@receiver(post_save, sender='announcements.Announcement')
def _on_announcement_save(sender, instance, created, **kwargs):
    if not created:
        return
    from apps.accounts.models import User
    from .models import Notification

    users = User.objects.filter(is_active=True)
    if instance.visibility == 'branch' and instance.target_branch_id:
        users = users.filter(branch=instance.target_branch.branch_name)
    elif instance.visibility == 'department' and instance.target_department_id:
        users = users.filter(department=instance.target_department.name)

    # Notification.id is a client-side uuid4 default, so each instance
    # already has its real pk before bulk_create — safe to push_live below
    # even though ignore_conflicts=True normally suppresses pk retrieval.
    notifications = [
        Notification(
            user=user,
            title='New Announcement',
            message=instance.title,
            notification_type='announcement',
            module='announcement',
            reference_id=str(instance.id),
            created_by=instance.posted_by,
        )
        for user in users
    ]
    Notification.objects.bulk_create(notifications, ignore_conflicts=True)
    for notification in notifications:
        _push_live(notification)


# ─── Promotion ──────────────────────────────────────────────────────────────────

@receiver(post_save, sender='accounts.PromotionRecord')
def _on_promotion_record_created(sender, instance, created, **kwargs):
    if not created:
        return

    designation_changed = instance.previous_designation != instance.new_designation
    role_changed        = instance.previous_role != instance.new_role
    if not designation_changed and not role_changed:
        # PromotionRecord.objects.create() is only ever called when at
        # least one of these actually changed (see EmployeeDetailView.put()'s
        # promotion_changed guard) — this is a defensive no-op, not an
        # expected case.
        return

    effective = instance.effective_date.strftime('%d %B %Y')
    employee, promoted_by = instance.employee, instance.promoted_by
    reference_id = str(instance.id)

    if designation_changed:
        # Unchanged from before for a designation-only change. When role
        # ALSO changed in the same edit, the message is extended to mention
        # it too — this is the one existing notification "appropriately
        # communicating the combined change" (per the no-duplicate-
        # notifications requirement), so no separate role-change
        # notification is sent in that case; see the else branch below,
        # which only ever fires for a role change with NO designation change.
        message = f'Congratulations! You have been promoted to {instance.new_designation}. Your new designation is effective from {effective}.'
        if role_changed:
            new_role_display = instance.new_role.replace('_', ' ').title()
            message += f' Your role has also been updated to {new_role_display}.'
        if instance.remarks:
            message += f' {instance.remarks}'
        title, notification_type, module = 'Congratulations on Your Promotion!', 'promotion', 'promotion'
    else:
        # role_changed is guaranteed True here (guarded above) — the one
        # case with no existing notification (previously silently skipped).
        old_role_display = (instance.previous_role or '').replace('_', ' ').title() or 'your previous role'
        new_role_display = instance.new_role.replace('_', ' ').title()
        message = f'Your role has been updated from {old_role_display} to {new_role_display}, effective {effective}.'
        if instance.remarks:
            message += f' {instance.remarks}'
        title, notification_type, module = 'Your Role Has Changed', 'role_change', 'role_change'

    # Deferred to transaction.on_commit: PromotionRecord.objects.create()
    # runs inside EmployeeDetailView.put()'s own transaction.atomic() block —
    # queuing the notification only after that transaction actually commits
    # means a change that later rolls back (for any reason) can never have
    # already notified the employee about a change that didn't happen.
    def _send():
        # _notify() already swallows its own exceptions internally — this
        # extra try/except is defense-in-depth so that even a broken/mocked
        # notification path can never surface past this transaction, which
        # has already committed successfully by the time this runs.
        try:
            _notify(employee, title, message, notification_type, module, reference_id, promoted_by)
        except Exception:
            logger.exception('Failed to send %s notification for employee %s', notification_type, employee.id)

        # Email — exactly one per PromotionRecord, never both, same
        # no-duplicate reasoning already applied to the in-app notification
        # above. Designation change (with or without an accompanying role
        # change) uses send_designation_change_email, which covers the role
        # change too in that combined case; a role-only change uses
        # send_role_change_email.
        try:
            if designation_changed:
                from apps.accounts.utils import send_designation_change_email
                send_designation_change_email(
                    employee, instance.previous_designation, instance.new_designation, instance.effective_date,
                    previous_role=instance.previous_role if role_changed else None,
                    new_role=instance.new_role if role_changed else None,
                )
            else:
                from apps.accounts.utils import send_role_change_email
                send_role_change_email(
                    employee, instance.previous_role, instance.new_role, instance.effective_date,
                )
        except Exception:
            logger.exception(
                '%s email failed for employee %s',
                'Designation-change' if designation_changed else 'Role-change', employee.id,
            )

    transaction.on_commit(_send)


# ─── Expense ────────────────────────────────────────────────────────────────────

def _resolve_expense_approver(employee):
    """One specific person to ping about a new expense, mirroring the priority
    apps.hrms.views.expenses._can_access_expense already uses to decide who
    may act on it: the reporting manager first, then assigned HR — but only
    if that specific person actually holds expenses.approve, since
    can_manage_team/HR-assignment alone don't imply approval rights (see that
    view's own ExpenseListCreateView.get scoping). Returns None rather than
    guessing when neither resolves, same as leave's l1_approver-less case."""
    from core.permissions import has_perm
    manager = employee.reporting_manager
    if manager and has_perm(manager, 'expenses.approve'):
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
    employee_name = employee.full_name or employee.email
    amount_str = f'{instance.amount:.2f}'

    if created:
        _notify(employee, 'Expense Submitted',
                f'Your expense "{instance.title}" has been submitted for approval.',
                'expense_submitted', 'expense', ref_id, employee)
        _send_lifecycle_email(employee, 'expense_submitted', {
            'employee_name': employee_name,
            'title':         instance.title,
            'category':      instance.get_category_display(),
            'amount':        amount_str,
            'expense_date':  instance.expense_date.strftime('%d %b %Y'),
        })

        approver = _resolve_expense_approver(employee)
        if approver:
            _notify(approver, 'New Expense Pending Approval',
                    f'{employee.full_name} submitted an expense — "{instance.title}".',
                    'expense_submitted', 'expense', ref_id, employee, category='approval')
            _send_lifecycle_email(approver, 'expense_pending_approval', {
                'approver_name': approver.full_name or approver.email,
                'employee_name': employee_name,
                'title':         instance.title,
                'category':      instance.get_category_display(),
                'amount':        amount_str,
            })
        return

    old_status = getattr(instance, '_old_status', None)
    if old_status == instance.status:
        return
    if instance.status == 'approved':
        _notify(employee, 'Expense Approved',
                f'Your expense "{instance.title}" has been approved.',
                'expense_status', 'expense', ref_id)
        _send_lifecycle_email(employee, 'expense_approved', {
            'employee_name': employee_name, 'title': instance.title, 'amount': amount_str,
        })
    elif instance.status == 'rejected':
        _notify(employee, 'Expense Rejected',
                f'Your expense "{instance.title}" has been rejected.',
                'expense_status', 'expense', ref_id)
        _send_lifecycle_email(employee, 'expense_rejected', {
            'employee_name': employee_name, 'title': instance.title, 'amount': amount_str,
        })


# ─── Separation ─────────────────────────────────────────────────────────────────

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
    sep_type = sep_request.get_separation_type_display()
    last_day = sep_request.proposed_last_working_day.strftime('%d %b %Y')

    _notify(employee, 'Separation Request Submitted',
            'Your separation request has been submitted successfully.',
            'separation_submitted', 'separation', ref_id, employee)
    _send_lifecycle_email(employee, 'separation_request_submitted', {
        'employee_name':              employee.full_name or employee.email,
        'separation_type':            sep_type,
        'proposed_last_working_day':  last_day,
        'notice_period_days':         str(sep_request.notice_period_days),
    })

    first_stage = sep_request.approval_stages.order_by('sequence').first()
    if first_stage and first_stage.approver:
        _notify(first_stage.approver, 'Separation Request Pending Your Approval',
                f'{employee.full_name}’s separation request needs your approval.',
                'separation_submitted', 'separation', ref_id, employee, category='approval')
        _send_lifecycle_email(first_stage.approver, 'separation_pending_approval', {
            'approver_name':              first_stage.approver.full_name or first_stage.approver.email,
            'employee_name':              employee.full_name or employee.email,
            'separation_type':            sep_type,
            'proposed_last_working_day':  last_day,
        })


def _dispatch_separation_status(instance, employee, ref_id, new_status) -> None:
    from apps.hrms.models import APPROVAL_PENDING, SEP_APPROVED, SEP_REJECTED, SEP_STAGE2_PENDING

    employee_name = employee.full_name or employee.email

    if new_status == SEP_STAGE2_PENDING:
        _notify(employee, 'Separation Request — Stage Approved',
                'Your separation request has moved to the next approval stage.',
                'separation_status', 'separation', ref_id)
        _send_lifecycle_email(employee, 'separation_stage_approved', {'employee_name': employee_name})

        next_stage = instance.approval_stages.filter(status=APPROVAL_PENDING).order_by('sequence').first()
        if next_stage and next_stage.approver:
            _notify(next_stage.approver, 'Separation Request Pending Your Approval',
                    f'{employee.full_name}’s separation request needs your approval.',
                    'separation_status', 'separation', ref_id, employee, category='approval')
            _send_lifecycle_email(next_stage.approver, 'separation_pending_approval', {
                'approver_name':              next_stage.approver.full_name or next_stage.approver.email,
                'employee_name':              employee_name,
                'separation_type':            instance.get_separation_type_display(),
                'proposed_last_working_day':  instance.proposed_last_working_day.strftime('%d %b %Y'),
            })
    elif new_status == SEP_APPROVED:
        _notify(employee, 'Separation Request Approved',
                'Your separation request has been fully approved.',
                'separation_status', 'separation', ref_id)
        _send_lifecycle_email(employee, 'separation_approved', {
            'employee_name':              employee_name,
            'proposed_last_working_day':  instance.proposed_last_working_day.strftime('%d %b %Y'),
        })
    elif new_status == SEP_REJECTED:
        _notify(employee, 'Separation Request Rejected',
                'Your separation request has been rejected.',
                'separation_status', 'separation', ref_id)
        _send_lifecycle_email(employee, 'separation_rejected', {'employee_name': employee_name})


# ─── Document Center ────────────────────────────────────────────────────────────

@receiver(post_save, sender='accounts.Document')
def _on_document_save(sender, instance, created, **kwargs):
    """Broadcasts a new Document Center upload — same shape as the
    Announcement broadcast above, but gated by is_document_enabled since,
    unlike an announcement, a document upload is exactly the kind of
    notification the settings page already promises users control over."""
    if not created:
        return
    from apps.accounts.models import User
    from .models import Notification

    users = User.objects.filter(is_active=True)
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
    for notification in notifications:
        _push_live(notification)
