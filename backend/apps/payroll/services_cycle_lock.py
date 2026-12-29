"""Take the row lock on a payroll cycle so two requests cannot change it at the same moment (a cancel racing a mark-paid)."""
from apps.payroll.models import PayrollCycle

FINISHED_STATUSES = (PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED, PayrollCycle.STATUS_CANCELLED)


def locked_cycle(cycle_id) -> PayrollCycle:
    """Re-read the cycle with its row locked until the surrounding transaction ends. Call only inside `transaction.atomic()`,
    then check the status again: it may have changed since the request first looked."""
    return PayrollCycle.objects.select_for_update(of=('self',)).select_related('branch').get(pk=cycle_id)
