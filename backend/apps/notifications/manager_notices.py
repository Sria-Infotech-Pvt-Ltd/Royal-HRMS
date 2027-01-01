"""
Keeps an employee's managers informed: the reporting manager (organisation chart) and the dotted-line manager (daily work).

Whoever has to decide a request gets an approval notice from the caller. The managers told here only need to know, so their notice
opens the employee's record. Nothing here raises: a notice that cannot be sent never undoes what triggered it.
"""
from __future__ import annotations

import logging

from django.utils.html import escape

logger = logging.getLogger(__name__)

MANAGER_TEMPLATE = 'manager_information'


def deciders(request) -> list:
    """Who a leave / work-from-home / correction request waits for now. A request without a named approver waits for the HR person of
    the employee's branch (nobody is placed above the employee in the organisation chart yet)."""
    if request.status == 'pending' and request.l1_approver_id:
        return [request.l1_approver]
    if request.status != 'l2_pending':
        return []
    if request.l2_approver_id:
        return [request.l2_approver]
    from apps.accounts.services_hr_partner import branch_hr_partner

    employee = request.employee
    partner = employee.hr if employee.hr_id and employee.hr.is_available else branch_hr_partner(employee.branch, employee=employee)
    return [partner] if partner is not None else []


def _has_template() -> bool:
    """The e-mail template arrives with a migration. Without it managers still get the notice in the app."""
    from apps.accounts.models import EmailTemplate

    return EmailTemplate.objects.filter(name=MANAGER_TEMPLATE, is_active=True).exists()


def inform_managers(employee, title: str, message: str, notification_type: str, module: str, *, told: tuple = (), is_emailed: bool = True) -> None:
    """`module` decides which of the manager's notification switches applies. `told`: people who already got their own message about
    this (the approver, the person who acted)."""
    from apps.accounts.services_manager_line import managers_to_inform
    from apps.notifications.signals import _MODULE_DEFAULT_CATEGORY, _notify, _send_lifecycle_email

    try:
        skipped = {person.pk for person in told if person is not None}
        managers = [manager for manager in managers_to_inform(employee) if manager.pk not in skipped]
        has_email = is_emailed and bool(managers) and _has_template()
    except Exception:
        logger.exception('Could not work out the managers to inform (%s)', notification_type)
        return
    for manager in managers:
        _notify(manager, title, message, notification_type, 'system', f'employee:{employee.employee_id}', employee,
                category=_MODULE_DEFAULT_CATEGORY.get(module))
        if has_email:
            _send_lifecycle_email(manager, MANAGER_TEMPLATE, {
                'manager_name': escape(manager.full_name or manager.email), 'employee_name': escape(employee.full_name or employee.email),
                'subject_line': title, 'message': escape(message),
            })
