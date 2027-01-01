"""
Who the organisation chart shows in a position: somebody who still works here and whose account is not disabled (user decision,
1 Jan 2027). The placement itself is not touched:

  * somebody who left: the seat is vacant and can be given to somebody else;
  * a disabled account: the seat is shown as vacant, but it is kept for them (`is_seat_kept`) until the account is enabled again or
    they leave. services_position_guard refuses to give it away, so the lists of vacant seats leave it out.
"""
from __future__ import annotations

from datetime import date

from django.db.models import BooleanField, ExpressionWrapper, Q
from django.utils import timezone

from apps.accounts.models import Placement, User
from apps.accounts.services_lifecycle_status import ended_separation_q


def absent_holders(as_of: date | None = None) -> dict:
    """{employee pk: has left} for everybody with a position who is not shown on `as_of` (default today).

    A chart of a past day shows who held the seats then: whether an account is disabled today says nothing about that day."""
    today = timezone.localdate()
    day = as_of or today
    has_left = ended_separation_q(day)
    absent = has_left
    if day >= today:
        has_left = has_left | Q(is_active=False)
        absent = has_left | Q(login_disabled=True)
    rows = (
        User.objects.filter(absent, pk__in=Placement.objects.values('employee_id'))
        .annotate(has_left=ExpressionWrapper(has_left, output_field=BooleanField())).values_list('pk', 'has_left')
    )
    return dict(rows)
