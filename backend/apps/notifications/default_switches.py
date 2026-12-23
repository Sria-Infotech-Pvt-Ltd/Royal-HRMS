"""The eight personal notification categories, exposed as registry switches over the existing NotificationSettings row."""
from .models import NotificationSettings
from .notification_switches import Switch

GROUP = 'General'

# field, icon, label, description: the same texts the page used before, so existing translations keep working.
_CATEGORIES = (
    ('is_leave_enabled', 'ti-beach', 'Leave Notifications', 'Receive notifications for leave requests, approvals, and rejections.'),
    ('is_expense_enabled', 'ti-receipt', 'Expense Notifications', 'Receive notifications for expense submissions, approvals, and rejections.'),
    ('is_separation_enabled', 'ti-door-exit', 'Separation Notifications', 'Receive notifications for separation requests, approvals, rejections, and status updates.'),
    ('is_payroll_enabled', 'ti-report-money', 'Payroll Notifications', 'Receive notifications for payslip generation and payroll updates.'),
    ('is_approval_enabled', 'ti-checkbox', 'Approval Notifications', 'Receive notifications when an action requires your approval.'),
    ('is_document_enabled', 'ti-file-text', 'Document Notifications', 'Receive notifications when documents are uploaded or require action.'),
    ('is_attendance_enabled', 'ti-clock', 'Attendance Notifications', 'Receive notifications for attendance-related actions or issues.'),
    ('is_system_enabled', 'ti-server', 'System Notifications', 'Receive important HRMS system notifications.'),
)


def _reader(field: str):
    def read(user) -> bool:
        row = NotificationSettings.objects.filter(user=user).first()
        return True if row is None else bool(getattr(row, field))
    return read


def _writer(field: str):
    def write(user, value: bool, ip_address) -> None:
        row, _ = NotificationSettings.objects.get_or_create(user=user)
        setattr(row, field, value)
        row.save(update_fields=[field, 'updated_at'])
    return write


def _can_edit(user) -> bool:
    from core.permissions import has_perm
    return has_perm(user, 'settings.edit')  # the page has always been editable only with settings.edit


def core_switches() -> list[Switch]:
    return [Switch(key=field, group=GROUP, label=label, description=description, icon=icon,
                   get=_reader(field), set=_writer(field), can_edit=_can_edit)
            for field, icon, label, description in _CATEGORIES]
