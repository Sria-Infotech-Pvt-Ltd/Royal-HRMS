"""
Fill in a record from an identity or bank document. The same four actions for a hire draft (views_hire_scan) and an employee (here):

GET   <record>/document-reading/            consent, which fields came from a document, and what this server can read
POST  <record>/document-reading/            read one document: {file, document_type, has_consent}
POST  <record>/document-reading/apply/      write the accepted values: {token, fields_to_use}
POST  <record>/document-reading/consent/    record that consent was given or withdrawn: {action}

Numbers leave the server only in their hidden form.
"""
from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import DocumentConsent, DocumentReading
from apps.accounts.serializers_document_reading import (
    ApplyReadingSerializer, ConsentDecisionSerializer, DocumentConsentSerializer, DocumentReadingSerializer, DocumentUploadSerializer,
)
from apps.accounts.services_document_corrections import is_as_read, readings
from apps.accounts.services_document_reading import (
    CONSENT_TEXT_VERSION, ReadingRefused, Subject, apply_reading, audit, consent_history, has_consent, read_document, record_consent,
)
from apps.accounts.throttles import DocumentReadingRateThrottle
from apps.accounts.views.shared import _employee_out_of_branch_scope, _get_employee
from core.document_ocr import UnreadableDocument, can_read_pictures
from core.optional_tables import has_table
from core.permissions import has_perm
from core.responses import error, first_error, get_client_ip, success

logger = logging.getLogger(__name__)

DENIED = 'You do not have permission to perform this action.'
_CONSENT_NEEDED = 'Record the person\'s consent before reading their documents.'
_NOT_KEPT_YET = 'Until the pending database update is applied, consent is noted in the audit log only and filled-in fields stay editable.'


def reading_state(subject: Subject) -> dict:
    is_ready = has_table(DocumentConsent) and has_table(DocumentReading)
    history = consent_history(subject)
    rows = readings(subject)
    values = subject.values() if rows else {}
    return {
        'is_ready': is_ready, 'waiting_message': '' if is_ready else _NOT_KEPT_YET, 'can_read_pictures': can_read_pictures(),
        'has_consent': bool(history) and history[0].action == DocumentConsent.ACTION_GIVEN, 'consent_text_version': CONSENT_TEXT_VERSION,
        'consent_history': DocumentConsentSerializer(history, many=True).data,
        'readings': [{**DocumentReadingSerializer(row).data, 'is_locked': is_as_read(row, values)} for row in rows],
    }


class SubjectView(APIView):
    """Finds whose record it is, after checking the right and the scope of the signed-in person."""
    permission_classes = [IsAuthenticated]
    permission = ''

    def find_subject(self, request, key) -> Subject | None:
        raise NotImplementedError

    def with_subject(self, request, key, action):
        if not has_perm(request.user, self.permission):
            return error(DENIED, http_status=status.HTTP_403_FORBIDDEN)
        subject = self.find_subject(request, key)
        return action(request, subject) if subject else error('Record not found.', http_status=status.HTTP_404_NOT_FOUND)


class ReadingActions(SubjectView):
    def get_throttles(self):
        return [DocumentReadingRateThrottle()] if self.request.method == 'POST' else []

    def get(self, request, key):
        return self.with_subject(request, key, lambda _request, subject: success('Document reading retrieved.', reading_state(subject)))

    def post(self, request, key):
        return self.with_subject(request, key, self._read)

    def _read(self, request, subject: Subject):
        serializer = DocumentUploadSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors).removeprefix('file: '), data=serializer.errors)
        sent = serializer.validated_data
        if not has_consent(subject):
            if not sent['has_consent']:
                return error(_CONSENT_NEEDED, data={'has_consent': _CONSENT_NEEDED})
            record_consent(subject, DocumentConsent.ACTION_GIVEN, request.user, get_client_ip(request))
        try:
            result = read_document(subject, sent['file'].read(), sent['file'].content_type, sent['document_type'], request.user)
        except UnreadableDocument as exc:
            return error(str(exc))
        audit(subject, request.user, 'document_read', {
            'document_type': sent['document_type'], 'fields': [row['field'] for row in result['fields']],
        }, get_client_ip(request))
        return success('Document read.' if result['fields'] else 'No details could be recognised in this document.', result)


class ReadingApply(SubjectView):
    def post(self, request, key):
        return self.with_subject(request, key, self._apply)

    def _apply(self, request, subject: Subject):
        serializer = ApplyReadingSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        sent = serializer.validated_data
        try:
            written = apply_reading(subject, sent['token'], sent['fields_to_use'], request.user, get_client_ip(request))
        except ReadingRefused as exc:
            return error(exc.message, data=exc.errors)
        return success('Details filled in.', {'fields': written, 'record': self.record(request, subject), 'reading': reading_state(subject)})

    def record(self, request, subject: Subject) -> dict:
        """The changed record as the screen may see it."""
        raise NotImplementedError


class ReadingConsent(SubjectView):
    def post(self, request, key):
        return self.with_subject(request, key, self._decide)

    def _decide(self, request, subject: Subject):
        serializer = ConsentDecisionSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        record_consent(subject, serializer.validated_data['action'], request.user, get_client_ip(request))
        return success('Consent recorded.', reading_state(subject))


# ── An existing employee (employees.edit, own branch or team) ────────────────

class EmployeeSubject:
    permission = 'employees.edit'

    def find_subject(self, request, key: str) -> Subject | None:
        employee = _get_employee(key)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return None
        return Subject(employee=employee)


class EmployeeDocumentReadingView(EmployeeSubject, ReadingActions):
    pass


class EmployeeDocumentReadingApplyView(EmployeeSubject, ReadingApply):
    def record(self, request, subject: Subject) -> dict:
        from apps.accounts.services_employee_edit import statutory_values
        from apps.accounts.views.shared import _employee_dict
        return {**_employee_dict(subject.employee)['profile'], **statutory_values(subject.employee)}


class EmployeeDocumentConsentView(EmployeeSubject, ReadingConsent):
    pass
