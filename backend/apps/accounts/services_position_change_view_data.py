"""Builds the JSON of position change requests and of the request form."""
from __future__ import annotations

from datetime import date

from django.utils import timezone

from apps.accounts.models import OrgUnit, PositionChangeRequest, User
from apps.accounts.services_manager_line import managers_above_position
from apps.accounts.services_placement import org_unit_name_for, seat_title
from apps.accounts.services_position_change_access import (
    RaiseAccess, cancel_scheduled_refusal, decide_refusal, raise_access, responsible_manager, workflow_settings,
)
from apps.accounts.services_position_change_history import person_name
from apps.accounts.services_position_change_rules import MAX_DAYS_AHEAD, held_placement, vacant_positions

STATUS = PositionChangeRequest


def person_ref(user: User | None) -> dict | None:
    return {'id': str(user.pk), 'employee_id': user.employee_id, 'name': person_name(user)} if user is not None else None


def request_row(change: PositionChangeRequest) -> dict:
    """One line of the list."""
    return {
        'id': str(change.pk),
        'request_number': change.request_number,
        'employee': {**(person_ref(change.employee) or {}), 'branch': change.employee.branch},
        'current_position': change.previous_position_title,
        'new_position': change.new_position_title,
        'current_department': change.previous_department,
        'new_department': change.new_department,
        'change_type': change.change_type,
        'change_type_display': change.get_change_type_display() if change.change_type else '',
        'requested_by': person_ref(change.requested_by),
        'submitted_at': change.submitted_at.isoformat() if change.submitted_at else None,
        'created_at': change.created_at.isoformat(),
        'effective_date': change.effective_date.isoformat() if change.effective_date else None,
        'status': change.status,
        'status_display': change.get_status_display(),
        'is_scheduled': change.is_scheduled,
    }


def _new_reporting_manager(change: PositionChangeRequest) -> User | None:
    """Who the organisation chart puts above the new position, while the change is still open. Afterwards the employee's record says it."""
    if change.new_position_id is None or change.applied_at or change.status in (STATUS.STATUS_REJECTED, STATUS.STATUS_CANCELLED):
        return None
    return next((person for person in managers_above_position(change.new_position) if person.pk != change.employee_id), None)


def _document_row(document) -> dict:
    return {'id': str(document.pk), 'file_name': document.file_name, 'file_size': document.file_size}


def request_detail(change: PositionChangeRequest, viewer: User) -> dict:
    is_raiser = viewer.pk == change.requested_by_id
    may_decide = decide_refusal(viewer, change) is None
    is_pending = change.status == STATUS.STATUS_PENDING
    return {
        **request_row(change),
        'current_reporting_manager': person_ref(responsible_manager(change.employee)),
        'new_reporting_manager': person_ref(_new_reporting_manager(change)),
        # Named in a request from before the organisation chart decided the reporting manager.
        'new_dotted_line_manager': person_ref(change.new_reporting_manager),
        'new_position_id': str(change.new_position_id) if change.new_position_id else None,
        'new_org_unit_id': str(change.new_position.org_unit_id) if change.new_position_id else None,
        'reason': change.reason,
        'comments': change.comments,
        'is_admin_override': change.is_admin_override,
        'override_reason': change.override_reason,
        'documents': [_document_row(document) for document in change.documents.all()],
        'decided_by': person_ref(change.decided_by),
        'decided_at': change.decided_at.isoformat() if change.decided_at else None,
        'decision_note': change.decision_note,
        'applied_at': change.applied_at.isoformat() if change.applied_at else None,
        'apply_error': change.apply_error,
        'can_edit': is_raiser and change.status == STATUS.STATUS_DRAFT,
        'can_decide': is_pending and may_decide,
        'can_cancel': (is_pending and is_raiser) or (change.is_scheduled and cancel_scheduled_refusal(viewer, change) is None),
    }


def open_requests(employee_ids) -> dict:
    """{employee pk: the request that keeps a new one from being raised}, for the employees that have one."""
    waiting = PositionChangeRequest.objects.filter(
        employee_id__in=list(employee_ids), status__in=[STATUS.STATUS_PENDING, STATUS.STATUS_APPROVED]).order_by('-submitted_at')
    found: dict = {}
    for change in waiting:
        if change.employee_id in found or not (change.status == STATUS.STATUS_PENDING or change.is_scheduled):
            continue
        found[change.employee_id] = {
            'id': str(change.pk), 'request_number': change.request_number, 'status': change.status, 'status_display': change.get_status_display(),
            'is_scheduled': change.is_scheduled, 'effective_date': change.effective_date.isoformat(), 'new_position': change.new_position_title,
        }
    return found


def change_state(viewer: User, employee: User) -> dict:
    """What the employee record shows about position changes: may the viewer raise one (or change it directly), and is one on its way."""
    access: RaiseAccess = raise_access(viewer, employee)
    return {
        'can_raise': access.is_allowed, 'is_admin_override': access.is_admin_override, 'is_direct': access.is_direct,
        'open_request': open_requests([employee.pk]).get(employee.pk) if access.is_allowed else None,
    }


def form_data(viewer: User, employee: User) -> dict:
    """The automatically filled part of the form, the raiser's own draft, and the limits of the effective date."""
    today = timezone.localdate()
    held = held_placement(employee, today)
    draft = PositionChangeRequest.objects.filter(employee=employee, requested_by=viewer, status=STATUS.STATUS_DRAFT).first()
    return {
        **change_state(viewer, employee),
        'employee': person_ref(employee),
        'department': org_unit_name_for(employee),
        'current_position': seat_title(held.position) if held else (employee.designation or ''),
        'current_position_since': held.effective_from.isoformat() if held else None,
        'reporting_manager': person_ref(responsible_manager(employee)),
        'draft': request_detail(draft, viewer) if draft else None,
        'max_backdate_days': workflow_settings().max_backdate_days,
        'max_days_ahead': MAX_DAYS_AHEAD,
        'change_types': [{'value': value, 'label': label} for value, label in PositionChangeRequest.TYPE_CHOICES],
    }


def form_options(employee: User, as_of: date) -> dict:
    """The dropdowns: positions vacant on `as_of` and the departments they are in."""
    seats = vacant_positions(employee, as_of)
    unit_ids = {seat.org_unit_id for seat in seats}
    return {
        'positions': [{
            'id': str(seat.pk), 'title': seat_title(seat), 'seat_name': seat.title, 'grade': seat.grade, 'org_unit_id': str(seat.org_unit_id),
            'org_unit_name': seat.org_unit.name, 'can_manage_team': seat.can_manage_team,
        } for seat in seats],
        'org_units': [{'id': str(unit.pk), 'name': unit.name} for unit in OrgUnit.objects.filter(pk__in=unit_ids).order_by('name')],
    }
