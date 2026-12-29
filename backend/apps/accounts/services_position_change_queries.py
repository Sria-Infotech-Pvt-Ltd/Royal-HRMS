"""Lists of position change requests: which ones a person may see, narrowed by the filters of the screen."""
from __future__ import annotations

from datetime import date

from django.db.models import Count, Q, QuerySet
from django.utils.dateparse import parse_date

from apps.accounts.models import PositionChangeRequest, User
from apps.accounts.services_position_change_access import can_review, reviewable_requests
from apps.accounts.services_position_change_errors import PositionChangeError

SCOPE_APPROVALS = 'approvals'
SCOPE_MINE = 'mine'
SORT_FIELDS = {
    'request_number': 'request_number', 'employee': 'employee__full_name', 'submitted_at': 'submitted_at',
    'effective_date': 'effective_date', 'status': 'status', 'change_type': 'change_type',
}


def requests_in_scope(user: User, scope: str) -> QuerySet:
    if scope == SCOPE_MINE:
        return PositionChangeRequest.objects.filter(requested_by=user)
    if scope != SCOPE_APPROVALS:
        raise PositionChangeError('Unknown list.')
    if not can_review(user):
        raise PositionChangeError('You do not have permission to review position changes.', http_status=403)
    return reviewable_requests(user)


def _date_param(params, name: str) -> date | None:
    raw = (params.get(name) or '').strip()
    if not raw:
        return None
    try:
        parsed = parse_date(raw)
    except ValueError:
        parsed = None
    if parsed is None:
        raise PositionChangeError('Enter dates as YYYY-MM-DD.', field=name)
    return parsed


def _order(rows: QuerySet, raw: str) -> QuerySet:
    is_descending, name = raw.startswith('-'), raw.lstrip('-')
    if name not in SORT_FIELDS:
        return rows.order_by('-submitted_at', '-created_at')
    return rows.order_by(('-' if is_descending else '') + SORT_FIELDS[name], '-created_at')


def filtered_requests(user: User, scope: str, params) -> QuerySet:
    rows = requests_in_scope(user, scope)
    status_filter, search, department = (str(params.get(name) or '').strip() for name in ('status', 'search', 'department'))
    if status_filter:
        if status_filter not in dict(PositionChangeRequest.STATUS_CHOICES):
            raise PositionChangeError('Unknown status.', field='status')
        rows = rows.filter(status=status_filter)
    if search:
        rows = rows.filter(
            Q(employee__full_name__icontains=search) | Q(employee__employee_id__icontains=search) | Q(request_number__icontains=search))
    if department:
        rows = rows.filter(Q(previous_department=department) | Q(new_department=department))
    requested_from, requested_to = _date_param(params, 'requested_from'), _date_param(params, 'requested_to')
    if requested_from:
        rows = rows.filter(submitted_at__date__gte=requested_from)
    if requested_to:
        rows = rows.filter(submitted_at__date__lte=requested_to)
    return _order(rows, str(params.get('sort') or '')).select_related('employee', 'requested_by')


def status_counts(user: User, scope: str) -> dict[str, int]:
    found = dict(requests_in_scope(user, scope).order_by().values_list('status').annotate(total=Count('pk')))
    return {value: found.get(value, 0) for value, _label in PositionChangeRequest.STATUS_CHOICES}


def list_departments(user: User, scope: str) -> list[str]:
    pairs = requests_in_scope(user, scope).order_by().values_list('previous_department', 'new_department').distinct()
    return sorted({name for pair in pairs for name in pair if name})
