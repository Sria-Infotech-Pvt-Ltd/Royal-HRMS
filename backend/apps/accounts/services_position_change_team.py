"""The people somebody may raise a position change for, as a list: what a reporting manager sees on the Position Changes page.

Who is in it is decided by raise_access(), the rule behind the Change Position button, so the list and the button always agree."""
from __future__ import annotations

from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.accounts.models import Placement, PositionChangeRequest, User
from apps.accounts.services_placement import org_unit_names_for
from apps.accounts.services_position_change_access import raise_access
from apps.accounts.services_position_change_view_data import open_requests, person_ref
from apps.accounts.services_position_editors import directly_changeable
from core.employee_order import employee_id_order


def _seats_today(people: list[User]) -> dict:
    """{employee pk: [the placement in force today]}, in one query."""
    today = timezone.localdate()
    rows = Placement.objects.filter(employee__in=people, effective_from__lte=today).exclude(effective_to__lt=today).select_related('position')
    return {row.employee_id: [row] for row in rows}


def raisable_people(actor: User, search: str = '') -> QuerySet:
    """Everybody `actor` may raise a change for. An active reporting manager from the org chart settles it in the query; only the people
    without one (a dotted-line manager, their reporting approver or the HR Admin exception) are looked at one by one."""
    others = User.objects.filter(is_active=True, login_disabled=False).exclude(pk=actor.pk)
    is_direct = directly_changeable(actor)   # an empty condition: everybody
    if not is_direct:
        return _matching(others, search)
    is_settled = Q(reporting_manager__is_active=True, reporting_manager__login_disabled=False, reporting_manager_from_org_chart=True)
    unmapped = list(others.exclude(is_settled).exclude(is_direct).select_related('reporting_manager', 'dotted_line_manager', 'reporting_approver'))
    seats, page_cache = _seats_today(unmapped), {}
    found = [person.pk for person in unmapped if raise_access(actor, person, placements=seats.get(person.pk, []), page_cache=page_cache).is_allowed]
    return _matching(others.filter((is_settled & Q(reporting_manager=actor)) | is_direct | Q(pk__in=found)), search)


def _matching(people: QuerySet, search: str) -> QuerySet:
    search = search.strip()
    if search:
        people = people.filter(Q(full_name__icontains=search) | Q(employee_id__icontains=search))
    return people.order_by(*employee_id_order())


def team_rows(actor: User, people: list[User]) -> list[dict]:
    """One line per person: the position held now, the request already on its way, and whether `actor` left a draft."""
    ids = [person.pk for person in people]
    departments, waiting = org_unit_names_for(ids), open_requests(ids)
    drafts = set(PositionChangeRequest.objects.filter(
        employee_id__in=ids, requested_by=actor, status=PositionChangeRequest.STATUS_DRAFT).values_list('employee_id', flat=True))
    return [{
        **person_ref(person),
        'current_position': person.designation or '',
        'department': departments.get(person.pk) or person.department or '',
        'open_request': waiting.get(person.pk),
        'has_draft': person.pk in drafts,
    } for person in people]
