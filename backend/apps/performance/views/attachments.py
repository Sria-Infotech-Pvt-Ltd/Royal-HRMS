"""Evidence the employee attaches to their self-review. Files are checked exactly like announcement attachments (the
extension, the declared type and the real bytes must agree; JPG / PNG / WebP images or PDF, at most 5 MB), stored under
a server-generated name in private storage, and handed out only as a short-lived signed link to people who may view the
appraisal."""
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import HttpResponseRedirect
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.announcements.models import AnnouncementAttachment
from apps.announcements.services_attachments import IMAGE_RULES, AttachmentError, check_upload
from core.responses import error, success
from core.storage import get_signed_url

from ..models import Goal, ReviewAttachment
from ..serializers_appraisal_parts import attachment_rows
from ..services_appraisal_workflow import SELF_EDITABLE
from ._shared import is_own, review_or_error

logger = logging.getLogger(__name__)
MAX_ATTACHMENTS = 10
DOWNLOAD_URL_TTL_SECONDS = 300


def _kind(file) -> str:
    declared = (getattr(file, 'content_type', '') or '').split(';')[0].strip().lower()
    return AnnouncementAttachment.TYPE_IMAGE if declared in IMAGE_RULES else AnnouncementAttachment.TYPE_DOCUMENT


def _goal_of(review, goal_id):
    if not goal_id:
        return None
    try:
        return Goal.objects.filter(pk=goal_id, employee_id=review.employee_id, cycle_id=review.cycle_id).first()
    except (ValueError, DjangoValidationError):
        return None


class ReviewAttachmentListView(APIView):
    """GET — the appraisal's evidence files. POST (multipart: file, goal?) — the employee adds one while the
    self-review is still editable."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, pk):
        review, failure = review_or_error(request.user, pk)
        if failure:
            return failure
        return success('Evidence retrieved.', attachment_rows(review))

    def post(self, request, pk):
        upload = request.FILES.get('file')
        if upload is None:
            return error('Choose a file to upload.')
        with transaction.atomic():
            review, failure = review_or_error(request.user, pk, is_own, lock=True)
            if failure:
                return failure
            if review.status not in SELF_EDITABLE:
                return error('Evidence can be added only until you submit your self-review.', http_status=409)
            if review.attachments.count() >= MAX_ATTACHMENTS:
                return error(f'You can attach at most {MAX_ATTACHMENTS} files to one appraisal.')
            goal = _goal_of(review, request.data.get('goal'))
            if request.data.get('goal') and goal is None:
                return error('Goal not found.', http_status=404)
            try:
                _, label = check_upload(upload, _kind(upload))
            except AttachmentError as exc:
                return error(str(exc))
            ReviewAttachment.objects.create(review=review, goal=goal, file=upload, original_name=label,
                                            uploaded_by=request.user)
        return success('Evidence uploaded.', attachment_rows(review), http_status=201)


class ReviewAttachmentDetailView(APIView):
    """GET — redirect to a short-lived signed link for the file. DELETE — the employee removes their own file while the
    self-review is still editable."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, attachment_id):
        review, failure = review_or_error(request.user, pk)
        if failure:
            return failure
        attachment = review.attachments.filter(pk=attachment_id).first()
        if attachment is None:
            return error('File not found.', http_status=404)
        response = HttpResponseRedirect(get_signed_url(attachment.file.name, DOWNLOAD_URL_TTL_SECONDS))
        response['Cache-Control'] = 'no-store'
        return response

    def delete(self, request, pk, attachment_id):
        with transaction.atomic():
            review, failure = review_or_error(request.user, pk, is_own, lock=True)
            if failure:
                return failure
            if review.status not in SELF_EDITABLE:
                return error('Evidence can be removed only until you submit your self-review.', http_status=409)
            attachment = review.attachments.filter(pk=attachment_id, uploaded_by=request.user).first()
            if attachment is None:
                return error('File not found.', http_status=404)
            name = attachment.file.name
            attachment.delete()
        try:
            ReviewAttachment._meta.get_field('file').storage.delete(name)
        except Exception:  # the record is gone either way; a stray stored file is only logged
            logger.warning('Could not delete stored appraisal evidence file for review %s', review.pk, exc_info=True)
        return success('Evidence removed.', attachment_rows(review))
