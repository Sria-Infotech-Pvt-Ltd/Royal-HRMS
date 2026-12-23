"""The "not submitted yet" list for a manager or HR: people in the actor's scope whose timesheet for a week is not handed in.
Same people the reminders go to (active, expected at work, not on leave all week), limited to the actor's authorised scope.
Needs the approve or report permission; a manager never sees people outside their team or branch."""
from __future__ import annotations

import datetime

from django.db.models import QuerySet

from core.employee_order import employee_id_order
from apps.accounts.models import User
from apps.attendance.models_timesheet import Timesheet
from apps.attendance.services_timesheet_access import PERM_APPROVE, PERM_REPORT
from apps.attendance.services_timesheet_common import due_date, today
from apps.attendance.services_timesheet_reminders import employees_to_remind
from core.access import employees_in_scope
from core.person_photos import photo_urls_for
from core.permissions import has_perm


def can_see_missing(actor) -> bool:
    return bool(actor and actor.pk and actor.is_active and (actor.is_superuser or has_perm(actor, PERM_APPROVE) or has_perm(actor, PERM_REPORT)))


def missing_queryset(actor, week_start: datetime.date, as_of: datetime.date | None = None) -> QuerySet:
    if not can_see_missing(actor):
        return User.objects.none()
    people = employees_to_remind(week_start, as_of or today()).exclude(pk=actor.pk)
    if not actor.is_superuser:
        people = people.filter(employees_in_scope(actor))
    return people.order_by(*employee_id_order(), 'email')


def missing_rows(people: list, week_start: datetime.date, as_of: datetime.date | None = None, request=None) -> list[dict]:
    """One row per person: who, and whether they have a draft, were sent back, or never started. `is_overdue` once the due date passed."""
    sheets = {sheet.employee_id: sheet for sheet in Timesheet.objects.filter(employee__in=people, week_start=week_start)}
    overdue = (as_of or today()) > due_date(week_start)
    photo_urls = photo_urls_for([person.pk for person in people], request)  # one query for the whole page
    return [
        {
            'employee': {'id': str(person.pk), 'name': person.full_name or person.email, 'employee_id': person.employee_id, 'profile_photo_url': photo_urls.get(person.pk)},
            'branch': person.branch or '',
            'state': sheets[person.pk].status if person.pk in sheets else 'not_started',
            'is_overdue': overdue,
        }
        for person in people
    ]
