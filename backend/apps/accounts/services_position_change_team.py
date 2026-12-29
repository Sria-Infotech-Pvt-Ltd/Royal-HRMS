"""The people somebody may raise a position change for, as a list: what a reporting manager sees on the Position Changes page.

Who is in it is decided by raise_access(), the rule behind the Change Position button, so the list and the button always agree."""
from __future__ import annotations

from django.db.models import F, Q, QuerySet
from django.utils import timezone

from apps.accounts.models import Placement, PositionChangeRequest, User
from apps.accounts.services_placement import org_unit_names_for
from apps.accounts.services_position_change_access import raise_access
from apps.accounts.services_position_change_view_data import open_requests, person_ref
from core.employee_order import employee_id_order


def _seats_today(people: list[User]) -> dict:
    """{employee pk: [the placement in force today]}, in one query."""
    today = timezone.localdate()
    rows = Placement.objects.filter(employee__in=people, effective_from__lte=today).exclude(effective_to__lt=today).select_related('position')
    return {row.employee_id: [row] for row in rows}


def raisable_people(actor: User, search: str = '') -> QuerySet:
    """Everybody `actor` may raise a change for. A stored, active reporting manager settles it in the query; only the people without
    one (their manager comes from the org chart, their reporting approver or the HR Admin exception) are looked at one by one."""
    others = User.objects.filter(is_active=True).exclude(pk=actor.pk)
    has_no_stored_manager = Q(reporting_manager__isnull=True) | Q(reporting_manager__is_active=False) | Q(reporting_manager=F('pk'))
    unmapped = list(others.filter(has_no_stored_manager).select_related('reporting_manager', 'reporting_approver'))
    seats, page_cache = _seats_today(unmapped), {}
    found = [person.pk for person in unmapped if raise_access(actor, person, placements=seats.get(person.pk, []), page_cache=page_cache).is_allowed]
    people = others.filter(Q(reporting_manager=actor) | Q(pk__in=found))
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
