"""
Supporting documents of a position change request.

POST   /position-changes/<id>/documents/                add a file to my draft (multipart field `file`)
GET    /position-changes/<id>/documents/<document_id>/  open it (streamed: the storage is private)
DELETE /position-changes/<id>/documents/<document_id>/  remove it from my draft

Files can only change while the request is a draft: what HR approved must stay what the manager sent.
"""
from __future__ import annotations

import logging
import re

import requests as http_req
from django.db import transaction
from django.http import StreamingHttpResponse
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import PositionChangeDocument, PositionChangeRequest
from apps.accounts.serializers_position_change import PositionChangeDocumentSerializer
from apps.accounts.services_position_change_access import visible_requests
from apps.accounts.services_position_change_files import delete_stored_files
from core.responses import error, first_error, success
from core.storage import StorageUnavailable

logger = logging.getLogger(__name__)

REQUEST_NOT_FOUND = 'Request not found.'
DOCUMENT_NOT_FOUND = 'Document not found.'
CONTENT_TYPES = {'pdf': 'application/pdf', 'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg'}


def _own_draft(user, pk) -> PositionChangeRequest | None:
    """Locked, so a file cannot be added while the same request is being submitted."""
    return PositionChangeRequest.objects.select_for_update().filter(pk=pk, requested_by=user, status=PositionChangeRequest.STATUS_DRAFT).first()


class PositionChangeDocumentListView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        serializer = PositionChangeDocumentSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        upload = serializer.validated_data['file']
        try:
            with transaction.atomic():
                change = _own_draft(request.user, pk)
                if change is None:
                    return error('Files can only be added to your own draft.', http_status=status.HTTP_404_NOT_FOUND)
                if change.documents.count() >= PositionChangeDocument.MAX_PER_REQUEST:
                    return error(f'At most {PositionChangeDocument.MAX_PER_REQUEST} files can be attached.')
                document = serializer.save(request=change, file_name=upload.name, file_size=upload.size, uploaded_by=request.user)
        except StorageUnavailable:
            return error('The file storage did not respond. Please try again.', http_status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return success('File attached.', PositionChangeDocumentSerializer(document).data, http_status=status.HTTP_201_CREATED)


class PositionChangeDocumentDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, document_id):
        document = PositionChangeDocument.objects.filter(pk=document_id, request_id=pk, request__in=visible_requests(request.user)).first()
        if document is None:
            return error(DOCUMENT_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
        try:
            upstream = http_req.get(document.file.url, stream=True, timeout=30)
            upstream.raise_for_status()
        except Exception as exc:  # the exception text holds the signed file address, so only its kind is logged
            logger.error('Position change document fetch failed id=%s (%s)', document.pk, type(exc).__name__)
            return error('File temporarily unavailable.', http_status=status.HTTP_502_BAD_GATEWAY)
        extension = document.file_name.rsplit('.', 1)[-1].lower()
        response = StreamingHttpResponse(upstream.iter_content(chunk_size=8192), content_type=CONTENT_TYPES.get(extension, 'application/octet-stream'))
        safe_name = re.sub(r'[^\w.\- ]', '_', document.file_name)
        response['Content-Disposition'] = f'inline; filename="{safe_name}"'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'no-store'
        return response

    def delete(self, request, pk, document_id):
        with transaction.atomic():
            change = _own_draft(request.user, pk)
            document = change.documents.filter(pk=document_id).first() if change else None
            if document is None:
                return error(DOCUMENT_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
            stored_file = document.file
            document.delete()
        delete_stored_files([stored_file])
        return success('File removed.')
