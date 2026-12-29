"""Writes the permanent record of a position change decision. Rows are only ever added: the database refuses to change or delete them."""
from __future__ import annotations

from apps.accounts.models import PositionChangeHistory, PositionChangeRequest, User

SYSTEM_NAME = 'System'


def person_name(user: User | None) -> str:
    return (user.full_name or user.email) if user is not None else ''


def record_history(change: PositionChangeRequest, *, is_by_system: bool = False) -> PositionChangeHistory:
    decided_by = None if is_by_system else change.decided_by
    return PositionChangeHistory.objects.create(
        request=change, request_number=change.request_number, employee=change.employee,
        previous_position=change.previous_position_title, new_position=change.new_position_title,
        previous_department=change.previous_department, new_department=change.new_department, change_type=change.change_type,
        requested_by=change.requested_by, requested_by_name=person_name(change.requested_by),
        decided_by=decided_by, decided_by_name=SYSTEM_NAME if is_by_system else person_name(decided_by),
        requested_at=change.submitted_at, decided_at=change.decided_at, effective_date=change.effective_date,
        reason=change.reason, decision_note=change.decision_note, final_status=change.status,
    )
