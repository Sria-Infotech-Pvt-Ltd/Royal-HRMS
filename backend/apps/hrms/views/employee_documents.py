import logging

from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.throttles import OwnDocumentsRateThrottle
from core.pagination import paginate, paginated_data
from core.permissions import HasCompletedOnboardingStatus
from core.responses import error, first_error, get_client_ip, success

from ..models import EMP_DOC_VERIFIED, EmployeeDocumentSubmission
from ..serializers import (
    DocumentFileSerializer,
    EmployeeDocumentSubmissionCreateSerializer,
    EmployeeDocumentSubmissionEditSerializer,
    EmployeeDocumentSubmissionSerializer,
)
from ..services_document_edit import DocumentEditError, edit_submission, replace_onboarding_document
from ..services_onboarding_documents import merge_with_onboarding_documents, onboarding_document_to_row

logger = logging.getLogger(__name__)


class EmployeeDocumentSubmissionListCreateView(APIView):
    """GET/POST /document-submissions/ — ESS "Documents" self-service
    submission list. Always scoped to the requesting employee; this is a
    private "my documents" view, not the org-wide Document Center. The
    employee is always resolved from request.user, never from client input,
    so a submission can never be created on someone else's behalf here."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        queryset = EmployeeDocumentSubmission.objects.filter(employee=request.user)
        # Documents uploaded during onboarding live in a different table; merge them in so the employee sees
        # everything they have ever submitted.
        submission_rows = EmployeeDocumentSubmissionSerializer(queryset, many=True).data
        rows = merge_with_onboarding_documents(request.user, submission_rows)
        page_obj, paginator = paginate(rows, request, default_page_size=20)
        return success('Document submissions retrieved.', paginated_data(paginator, page_obj, list(page_obj.object_list)))

    def post(self, request):
        serializer = EmployeeDocumentSubmissionCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        submission = serializer.save(employee=request.user)
        logger.info(
            'Document submission %s (%s) recorded for %s',
            submission.file_name, submission.category, request.user.email,
        )
        return success(
            'Document submitted for verification.',
            EmployeeDocumentSubmissionSerializer(submission).data,
            http_status=201,
        )


class EmployeeDocumentSubmissionDetailView(APIView):
    """PATCH/DELETE /document-submissions/<id>/ — an employee correcting or
    withdrawing one of their own submissions. Scoped to request.user, so
    another employee's submission 404s rather than leaking its existence. A
    document HR has already verified is part of the employee's record and
    cannot be changed or removed from here."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_throttles(self):
        return [OwnDocumentsRateThrottle()] if self.request.method == 'PATCH' else super().get_throttles()

    def patch(self, request, pk):
        serializer = EmployeeDocumentSubmissionEditSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            submission = edit_submission(request.user, pk, dict(serializer.validated_data), get_client_ip(request))
        except DocumentEditError as exc:
            return error(exc.message, http_status=exc.http_status)
        logger.info('Document submission %s changed by %s', submission.pk, request.user.pk)
        return success('Document saved. HR will verify it again.', EmployeeDocumentSubmissionSerializer(submission).data)

    def delete(self, request, pk):
        submission = EmployeeDocumentSubmission.objects.filter(pk=pk, employee=request.user).first()
        if submission is None:
            return error('Document not found.', http_status=404)
        if submission.status == EMP_DOC_VERIFIED:
            return error('A verified document cannot be deleted. Please contact HR.', http_status=400)

        file_name = submission.file_name
        if submission.file:
            try:
                submission.file.delete(save=False)
            except Exception:
                # A storage hiccup must not block the employee from removing the record;
                # the orphaned file is logged for cleanup.
                logger.exception('Could not remove stored file for document submission %s', submission.pk)
        submission.delete()
        logger.info('Document submission %s deleted by %s', file_name, request.user.email)
        return success('Document deleted.', None)


class MyOnboardingDocumentView(APIView):
    """PATCH /document-submissions/onboarding/<id>/ — the employee replaces the file of a document that came with their onboarding.
    Only after onboarding: until then the onboarding form itself manages these documents."""
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [OwnDocumentsRateThrottle]

    def patch(self, request, pk: int):
        serializer = DocumentFileSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            document = replace_onboarding_document(request.user, pk, serializer.validated_data['file'], get_client_ip(request))
        except DocumentEditError as exc:
            return error(exc.message, http_status=exc.http_status)
        logger.info('Onboarding document %s replaced by %s', document.pk, request.user.pk)
        return success('Document saved. HR will verify it again.', onboarding_document_to_row(document))
