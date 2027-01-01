"""
An employee corrects one of their own documents while HR has not verified it: a wrong category or expiry date, or a wrong file.

Two tables hold these documents (services_onboarding_documents): what the employee submitted later, and what came with onboarding. A new
file always goes back to HR as pending. A verified document is part of the employee's record and can only be changed by HR.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.db.models.fields.files import FieldFile
from django.utils import timezone

from apps.accounts.models import AuditLog, EmployeeDocument, User

from .models import EMP_DOC_PENDING, EMP_DOC_TAX_PROOF, EMP_DOC_VERIFIED, EmployeeDocumentSubmission

logger = logging.getLogger(__name__)

VERIFIED_MESSAGE = 'A verified document cannot be changed. Please contact HR.'
NOTHING_CHANGED = 'Nothing was changed.'
TAX_PROOF_CATEGORY = 'Proof of a tax declaration keeps its category.'


class DocumentEditError(Exception):
    def __init__(self, message: str, http_status: int = 400):
        super().__init__(message)
        self.message, self.http_status = message, http_status


def edit_submission(employee: User, pk, values: dict, ip_address: str | None) -> EmployeeDocumentSubmission:
    """`values` is the checked input: any of category, expiry_date (None clears it), reference_number and file."""
    with transaction.atomic():
        submission = EmployeeDocumentSubmission.objects.select_for_update().filter(pk=pk, employee=employee).first()
        if submission is None:
            raise DocumentEditError('Document not found.', 404)
        if submission.status == EMP_DOC_VERIFIED:
            raise DocumentEditError(VERIFIED_MESSAGE)
        if submission.tax_item and values.get('category', EMP_DOC_TAX_PROOF) != EMP_DOC_TAX_PROOF:
            raise DocumentEditError(TAX_PROOF_CATEGORY)
        new_file = values.get('file')
        fields = [key for key, value in values.items() if key != 'file' and getattr(submission, key) != value]
        if not fields and new_file is None:
            raise DocumentEditError(NOTHING_CHANGED)

        changes = {'employee': employee.employee_id, 'changed': sorted([*fields, *(['file'] if new_file else [])])}
        for key in fields:
            setattr(submission, key, values[key])
        if new_file is not None:
            changes['replaced'] = submission.file_name
            _remove_after_commit(submission.file)
            submission.file, submission.file_name, submission.submitted_at = new_file, new_file.name[:255], timezone.now()
        # Whatever HR said was about the document as it was.
        submission.status, submission.reviewed_at, submission.reviewed_by = EMP_DOC_PENDING, None, None
        submission.save()
        _record(employee, 'document_edited', submission.pk, changes, ip_address)
    return submission


def replace_onboarding_document(employee: User, pk: int, new_file, ip_address: str | None) -> EmployeeDocument:
    """The new file is a new row, as when HR replaces one: a decision HR is making about the old file can then never fall on the new one."""
    with transaction.atomic():
        old = EmployeeDocument.objects.select_for_update().filter(pk=pk, user=employee).first()
        if old is None:
            raise DocumentEditError('Document not found.', 404)
        if old.verification_status == EmployeeDocument.VERIFICATION_VERIFIED:
            raise DocumentEditError(VERIFIED_MESSAGE)
        document = EmployeeDocument.objects.create(
            user=employee, document_type=old.document_type, file=new_file, file_name=new_file.name[:255], file_size=new_file.size,
        )
        replaced = {'id': old.pk, 'file_name': old.file_name, 'file_size': old.file_size}
        _remove_after_commit(old.file)
        old.delete()
        _record(employee, 'document_replaced', document.pk, {
            'employee': employee.employee_id, 'document_type': document.document_type, 'file_name': document.file_name, 'replaced': [replaced],
        }, ip_address)
    return document


def _record(employee: User, action: str, pk, changes: dict, ip_address: str | None) -> None:
    AuditLog.objects.create(
        user=employee, action=action, module='documents', object_id=str(pk), changes=changes, branch=employee.branch, ip_address=ip_address,
    )


def _remove_after_commit(stored: FieldFile) -> None:
    """Delete a replaced file from the storage, but only once the new one is certain to be on record."""
    if not stored:
        return
    name, storage = stored.name, stored.storage

    def remove() -> None:
        try:
            storage.delete(name)
        except Exception:
            # The document is already replaced; a file left behind is logged for cleanup.
            logger.exception('Could not remove a replaced document file')

    transaction.on_commit(remove)
