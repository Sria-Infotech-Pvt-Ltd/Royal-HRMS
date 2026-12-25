"""
Profile photo — self-service upload for the requesting user's own display
photo (shown in the sidebar, header, and Profile page). Every authenticated
user manages their own, including system_admin — this is identity display,
not a permission-gated HR action.

Deliberately its own file, not views.py (already far past the 300-line
convention) — mirrors the split pattern used elsewhere (e.g.
apps.attendance.views.face_registration).
"""
from __future__ import annotations

import logging

from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.responses import error, first_error, success

from apps.accounts.serializers_profile_photo import ProfilePhotoUploadSerializer

logger = logging.getLogger(__name__)


def _delete_later(name: str) -> None:
    """Delete a replaced / removed photo file in the background, after the response — the
    storage round trip (Cloudinary) used to add seconds to every upload. If the task queue
    cannot be reached, delete it right away as before."""
    if not name:
        return
    from apps.accounts.tasks import delete_replaced_profile_photo_task

    def _dispatch():
        try:
            delete_replaced_profile_photo_task.delay(name)
        except Exception:  # noqa: BLE001 — broker down: fall back to the old inline delete
            logger.warning('Task queue unavailable; deleting old profile photo %s inline', name)
            try:
                from apps.accounts.models import User
                User._meta.get_field('profile_photo').storage.delete(name)
            except Exception:  # noqa: BLE001 — a leftover file is harmless
                logger.exception('Could not delete old profile photo %s', name)
    transaction.on_commit(_dispatch)


def _photo_url(user, request) -> str | None:
    if not user.profile_photo:
        return None
    return request.build_absolute_uri(user.profile_photo.url) if request else user.profile_photo.url


class ProfilePhotoView(APIView):
    """
    POST   /api/employees/me/photo/  — upload or replace own profile photo
    DELETE /api/employees/me/photo/  — remove own profile photo
    """

    permission_classes = [IsAuthenticated]
    parser_classes     = [MultiPartParser, FormParser]

    def post(self, request: Request) -> Response:
        serializer = ProfilePhotoUploadSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                first_error(serializer.errors),
                data=serializer.errors,
                http_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        user = request.user
        # Replace the photo; the old file is removed from storage in the background.
        old_name = user.profile_photo.name if user.profile_photo else ''
        user.profile_photo = serializer.validated_data['photo']
        user.save(update_fields=['profile_photo', 'updated_at'])
        if old_name and old_name != user.profile_photo.name:
            _delete_later(old_name)

        logger.info('Profile photo updated by %s', user.email)
        return success('Profile photo updated successfully.', {
            'profile_photo_url': _photo_url(user, request),
        })

    def delete(self, request: Request) -> Response:
        user = request.user
        if user.profile_photo:
            old_name = user.profile_photo.name
            user.profile_photo = None
            user.save(update_fields=['profile_photo', 'updated_at'])
            _delete_later(old_name)

        logger.info('Profile photo removed by %s', user.email)
        return success('Profile photo removed successfully.', {'profile_photo_url': None})
