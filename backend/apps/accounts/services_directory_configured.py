"""Directory fields that come from the company's own setup: document types and the fields it added to onboarding."""
from __future__ import annotations

from django.db.models import Q

from apps.accounts import services_directory_expressions as computed
from apps.accounts.models import DocumentTypeConfig, EmployeeDocument, OnboardingFieldConfig
from apps.accounts.services_directory_base import BANK, CONTACT, DOCUMENTS, EDUCATION, PERSONAL, RECORDS, SENSITIVE, DirectoryField, fields_of
from apps.accounts.services_directory_sources import CHOICE, PRESENCE, TEXT, DirectoryRow, Source

_CATEGORY_BY_STEP = {
    OnboardingFieldConfig.STEP_PERSONAL: PERSONAL, OnboardingFieldConfig.STEP_EDUCATION: EDUCATION,
    OnboardingFieldConfig.STEP_BANK: BANK, OnboardingFieldConfig.STEP_EMERGENCY: CONTACT,
}
_NOT_UPLOADED = 'not_uploaded'


def _document(type_key: str) -> Source:
    def read(row: DirectoryRow) -> str:
        found = [document for document in row.user.employee_documents.all() if document.document_type == type_key]
        return ', '.join(dict.fromkeys(f'Uploaded ({document.get_verification_status_display()})' for document in found)) or 'Not uploaded'

    return Source(
        read, kind=CHOICE,
        choices=((_NOT_UPLOADED, 'Not uploaded'), *((value, f'Uploaded ({label})') for value, label in EmployeeDocument.VERIFICATION_CHOICES)),
        choice_q=lambda value: ~computed.has_document(type_key) if value == _NOT_UPLOADED else computed.has_document(type_key, value),
    )


def _missing_documents(required: list[tuple[str, str]]) -> Source:
    def read(row: DirectoryRow) -> str:
        uploaded = {document.document_type for document in row.user.employee_documents.all()}
        return ', '.join(label for key, label in required if key not in uploaded)

    def nothing_missing() -> Q:
        found = Q()
        for key, _label in required:
            found &= computed.has_document(key)
        return found

    return Source(read, kind=PRESENCE, empty_q=nothing_missing)


def _company_defined(config: OnboardingFieldConfig) -> Source:
    if config.field_type == OnboardingFieldConfig.TYPE_FILE:
        return Source(
            lambda row: ', '.join(f.file_name for f in row.user.custom_field_files.all() if f.field_key == config.field_key),
            ('custom_field_files__file_name',), where=Q(custom_field_files__field_key=config.field_key),
        )

    def read(row: DirectoryRow):
        value = (row.profile.custom_field_values or {}).get(config.field_key) if row.profile else None
        return ', '.join(map(str, value)) if isinstance(value, list) else value
    return Source(read, expression=computed.company_field(config.field_key), kind=TEXT)


def configured_fields() -> list[DirectoryField]:
    types = list(DocumentTypeConfig.objects.filter(visible=True).values_list('type_key', 'label', 'required'))
    fields = fields_of(DOCUMENTS, RECORDS, [(f'document:{key}', f'{label} (Document)', _document(key)) for key, label, _ in types])
    required = [(key, name) for key, name, is_required in types if is_required]
    fields += fields_of(DOCUMENTS, RECORDS, [('missing_documents', 'Missing Required Documents', _missing_documents(required))])
    for config in OnboardingFieldConfig.objects.filter(is_custom=True, visible=True):
        is_file = config.field_type == OnboardingFieldConfig.TYPE_FILE
        category = DOCUMENTS if is_file else _CATEGORY_BY_STEP.get(config.step, PERSONAL)
        # A company's own bank-step field may hold an account number, so it is protected and masked like the built-in ones.
        fields.append(DirectoryField(
            f'custom:{config.field_key}', config.label, category, _company_defined(config),
            SENSITIVE if category == BANK else RECORDS, is_masked=category == BANK,
        ))
    return fields
