"""
The notice period of a separation request. It comes from the employee's terms (accounts.services_notice_period: 30 days on probation, 60
after confirmation, or the number agreed with them), not from whoever fills in the form. Only HR filing for somebody else may set another
number; that is written into the request's history. The number decides the shortfall in the final settlement.
"""
from __future__ import annotations

from apps.accounts.services_notice_period import notice_days
from apps.hrms.models import SEPARATION_NOTICE_PERIOD_APPLICABLE_TYPES


def set_notice(values: dict, employee, *, is_own_request: bool) -> str:
    """Put the notice period into a validated request. Returns the line for the request's history when HR chose another number, else ''."""
    if values.get('separation_type') not in SEPARATION_NOTICE_PERIOD_APPLICABLE_TYPES:
        values['notice_period_days'] = 0
        return ''
    due = notice_days(employee)
    chosen = values.get('notice_period_days')
    if is_own_request or chosen is None or chosen == due:
        values['notice_period_days'] = due
        return ''
    return f'Notice period set to {chosen} days; the employee\'s terms say {due} days.'
