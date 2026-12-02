"""
Journal export. Aira has no general ledger of its own (the old `JournalEntry` table belongs to the live payroll run and is unused), so the
new engine produces an EXPORTABLE journal through a small adapter interface. To connect an accounting system later, add an adapter:

    class MyLedgerAdapter(JournalAdapter):
        key, label, content_type, extension = 'myledger', 'My Ledger', 'application/json', 'json'
        def render(self, journal, lines) -> bytes: ...

and register it in ADAPTERS. CSV and JSON ship now. Exporting needs payroll.view and is audit-logged (reference and format only).
"""
from __future__ import annotations

import csv
import io
import json
from decimal import Decimal

from django.utils import timezone

from apps.payroll.models_accounting import PayrollJournal
from apps.payroll.services_salary_masters import audit


class JournalAdapter:
    key = ''
    label = ''
    content_type = 'application/octet-stream'
    extension = ''

    def render(self, journal: PayrollJournal, lines: list) -> bytes:       # pragma: no cover - interface
        raise NotImplementedError


class CsvAdapter(JournalAdapter):
    key, label, content_type, extension = 'csv', 'CSV', 'text/csv', 'csv'

    def render(self, journal, lines) -> bytes:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(['reference', 'kind', 'posting_date', 'account', 'cost_centre', 'debit', 'credit', 'narration'])
        for line in lines:
            writer.writerow([journal.reference, journal.kind, journal.posting_date, line.account_code, line.cost_centre, line.debit, line.credit, line.narration])
        return out.getvalue().encode('utf-8')


class JsonAdapter(JournalAdapter):
    key, label, content_type, extension = 'json', 'JSON', 'application/json', 'json'

    def render(self, journal, lines) -> bytes:
        body = {'reference': journal.reference, 'kind': journal.kind, 'status': journal.status, 'posting_date': str(journal.posting_date), 'shadow': journal.is_shadow,
                'total_debit': str(journal.total_debit), 'total_credit': str(journal.total_credit),
                'lines': [{'account': line.account_code, 'cost_centre': line.cost_centre, 'debit': str(line.debit), 'credit': str(line.credit), 'narration': line.narration}
                          for line in lines]}
        return json.dumps(body, indent=2, default=lambda value: str(value) if isinstance(value, Decimal) else value).encode('utf-8')


ADAPTERS = {adapter.key: adapter() for adapter in (CsvAdapter, JsonAdapter)}


def export_journal(journal: PayrollJournal, key: str, user) -> tuple:
    """(file name, content type, bytes). Raises KeyError for an unknown format."""
    adapter = ADAPTERS[key]
    content = adapter.render(journal, list(journal.lines.all()))
    journal.last_exported_at = timezone.now()
    journal.save(update_fields=['last_exported_at', 'updated_at'])
    audit(user, 'payroll_journal_exported', journal, {'format': key})
    return f'{journal.reference}.{adapter.extension}', adapter.content_type, content
