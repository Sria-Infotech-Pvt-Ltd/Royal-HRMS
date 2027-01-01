"""In-app (and phone) notices for work-from-home requests: the approver is asked, the employee hears the answer, managers are told."""
from __future__ import annotations

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.notifications.manager_notices import deciders, inform_managers
from apps.notifications.signals import _notify
from core.date_utils import format_date_display

SENDER = 'hrms.WorkFromHomeRequest'
MODULE = 'permission'   # the notice opens the approvals page for an approver and the person's own requests for the employee
TYPE = 'permission'
_OUTCOMES = {'approved': 'approved', 'rejected': 'rejected'}


@receiver(pre_save, sender=SENDER)
def _capture_status(sender, instance, **kwargs):
    instance._old_status = sender.objects.filter(pk=instance.pk).values_list('status', flat=True).first() if not instance._state.adding else None


def _dates(instance) -> str:
    start, end = format_date_display(instance.start_date), format_date_display(instance.end_date)
    return start if start == end else f'{start} to {end}'


def _ask(instance) -> list:
    approvers = deciders(instance)
    for approver in approvers:
        _notify(approver, 'Work From Home Request Pending', f'{instance.employee.full_name} asked to work from home: {_dates(instance)}.',
                TYPE, MODULE, str(instance.pk), instance.employee, category='approval')
    return approvers


@receiver(post_save, sender=SENDER)
def _on_request_save(sender, instance, created, **kwargs):
    employee, dates = instance.employee, _dates(instance)
    if created:
        approvers = _ask(instance)
        inform_managers(employee, 'Work From Home Requested in Your Team', f'{employee.full_name} asked to work from home: {dates}.',
                        TYPE, 'attendance', told=tuple(approvers), is_emailed=False)
        return
    if instance._old_status == instance.status:
        return
    if instance.status == 'l2_pending':
        _ask(instance)
    elif instance.status in _OUTCOMES:
        outcome = _OUTCOMES[instance.status]
        _notify(employee, f'Work From Home {outcome.title()}', f'Your work from home request ({dates}) has been {outcome}.', TYPE, MODULE, str(instance.pk))
