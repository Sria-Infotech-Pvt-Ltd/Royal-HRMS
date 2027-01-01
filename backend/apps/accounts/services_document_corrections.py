"""
A field that was read from a document is read-only. Correcting it needs a reason, which is kept with the reading and in the audit log.

The rule holds only while the record still shows what the document showed: once a value was corrected (here, or through an approved
change of the employee's own details) it is an ordinary value again.
"""
from __future__ import annotations

from django.utils import timezone

from apps.accounts.models import DocumentReading, User
from apps.accounts.services_document_reading import Subject, as_text, audit
from core.encrypted_fields import blind_index
from core.optional_tables import has_table

MIN_REASON_LENGTH = 5
MAX_REASON_LENGTH = 300
_REASON_NEEDED = 'This was read from a document. Give a reason to correct it.'


def readings(subject: Subject) -> list[DocumentReading]:
    if not has_table(DocumentReading):
        return []
    return list(DocumentReading.objects.filter(**subject.lookup).select_related('read_by', 'corrected_by'))


def is_as_read(reading: DocumentReading, values: dict) -> bool:
    current = as_text(values.get(reading.field))
    return bool(current) and blind_index(current) == reading.value_hash


def _reason(reasons, field: str) -> str:
    return as_text(reasons.get(field)) if isinstance(reasons, dict) else ''


def changed_readings(subject: Subject, data: dict) -> list[DocumentReading]:
    """The read-only fields this request would change."""
    held = [row for row in readings(subject) if row.field in data]
    values = subject.values() if held else {}
    return [row for row in held if is_as_read(row, values) and as_text(data[row.field]) != as_text(values.get(row.field))]


def missing_reasons(changed: list[DocumentReading], reasons) -> dict[str, str]:
    return {row.field: _REASON_NEEDED for row in changed if not MIN_REASON_LENGTH <= len(_reason(reasons, row.field)) <= MAX_REASON_LENGTH}


def record_corrections(subject: Subject, changed: list[DocumentReading], reasons, actor: User, ip_address: str | None) -> None:
    for row in changed:
        row.corrected_by, row.corrected_at, row.correction_reason = actor, timezone.now(), _reason(reasons, row.field)
        row.save(update_fields=['corrected_by', 'corrected_at', 'correction_reason', 'updated_at'])
        audit(subject, actor, 'document_value_corrected', {
            'field': row.field, 'document_type': row.document_type, 'reason': row.correction_reason,
        }, ip_address)
