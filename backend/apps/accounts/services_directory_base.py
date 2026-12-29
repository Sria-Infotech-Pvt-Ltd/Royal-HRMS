"""What an Employee Directory field is, its categories, and the permissions that open the protected ones."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from apps.accounts.services_directory_sources import PRESENCE, DirectoryRow, Source

SENSITIVE = 'employees.view_sensitive'
PAYROLL = 'payroll.view'
RECORDS = 'onboarding.edit'

BASIC, JOB, STATUS, CONTACT, PERSONAL = 'basic', 'job', 'status', 'contact', 'personal'
EDUCATION, EXPERIENCE, STATUTORY, BANK = 'education', 'experience', 'statutory', 'bank'
SALARY, DOCUMENTS = 'salary', 'documents'
CATEGORIES = (
    (BASIC, 'Basic'), (JOB, 'Job'), (STATUS, 'Employee Status'), (CONTACT, 'Contact'), (PERSONAL, 'Personal'),
    (EDUCATION, 'Education Details'), (EXPERIENCE, 'Previous Employment'), (STATUTORY, 'Statutory'), (BANK, 'Bank Details'),
    (SALARY, 'Salary Details'), (DOCUMENTS, 'Documents'),
)

# Always shown: the pinned Employee column (photo, name and Employee ID).
PINNED_KEYS = ('full_name', 'employee_id')
# The table before anyone chooses columns, and "Reset to default".
DEFAULT_COLUMNS = ('designation', 'department', 'employee_type', 'branch', 'status', 'date_of_joining', 'reporting_manager')
DEFAULT_KEYS = frozenset({*PINNED_KEYS, *DEFAULT_COLUMNS})


@dataclass(frozen=True)
class DirectoryField:
    key: str
    label: str
    category: str
    source: Source
    permission: str | None = None
    is_masked: bool = False

    def read(self, row: DirectoryRow) -> Any:
        return self.source.read(row)

    @property
    def filter_kind(self) -> str:
        """A masked number can only be asked for as given or not given, so a filter never helps to guess it."""
        return PRESENCE if self.is_masked else self.source.filter_kind

    @property
    def is_sortable(self) -> bool:
        return not self.is_masked and self.source.is_sortable


def fields_of(category: str, permission: str | None, rows: list[tuple[str, str, Source]]) -> list[DirectoryField]:
    return [DirectoryField(key, label, category, source, permission, is_masked=source.is_encrypted) for key, label, source in rows]
