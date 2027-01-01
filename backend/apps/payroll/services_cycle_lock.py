"""Take the row lock on a payroll cycle so two requests cannot change it at the same moment (a cancel racing a mark-paid)."""
from apps.payroll.models import PayrollCycle

FINISHED_STATUSES = (PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED, PayrollCycle.STATUS_CANCELLED)


def locked_cycle(cycle_id) -> PayrollCycle:
    """Re-read the cycle with its row locked until the surrounding transaction ends. Call only inside `transaction.atomic()`,
    then check the status again: it may have changed since the request first looked."""
    return PayrollCycle.objects.select_for_update(of=('self',)).select_related('branch').get(pk=cycle_id)


def separate_release_refusal(cycle, user, action: str) -> str:
    """When the company requires it (PayrollSettings.separate_payroll_release_required), whoever created or calculated a payroll
    cannot also confirm its salary transfer or mark it paid. Returns the refusal text, or '' when the action may go ahead."""
    from apps.payroll.models import PayrollSettings

    settings_obj = PayrollSettings.objects.first()
    if not (settings_obj and settings_obj.separate_payroll_release_required):
        return ''
    if user.pk in (cycle.created_by_id, cycle.processed_by_id):
        return f'You prepared this payroll, so another person must {action} it.'
    return ''
