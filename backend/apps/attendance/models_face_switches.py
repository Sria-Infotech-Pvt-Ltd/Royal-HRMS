"""
In-app on/off switches for the Face ID upgrades (Settings -> Attendance Rules -> "Face ID upgrades" card).

One row for the whole installation. Every switch defaults to OFF, so a database without the row (or with the row at
its defaults) behaves exactly as before the upgrades. The server's environment variables still win when they are set
(FACE_SERVER_CROP_CHECK on the backend, NEXT_PUBLIC_FACE_* in a frontend build) - that is the emergency override;
see services_face_switches.py.

No `choices=` on purpose (scripts/check_no_new_choices.py): the allowed server-check values are validated in the
view's serializer.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class FaceCaptureSwitches(models.Model):
    SERVER_CHECK_OFF = 'off'
    SERVER_CHECK_RECORD = 'record'
    SERVER_CHECK_ENFORCE = 'enforce'
    SERVER_CHECK_MODES = (SERVER_CHECK_OFF, SERVER_CHECK_RECORD, SERVER_CHECK_ENFORCE)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Always True and unique: the table can never hold a second row.
    singleton = models.BooleanField(default=True, unique=True, editable=False)
    hd_camera = models.BooleanField(default=False, help_text='Ask the camera for 1280x720 instead of 640x480.')
    roi_detect = models.BooleanField(default=False, help_text='Re-detect a small face on a full-resolution crop.')
    pixel_gate = models.BooleanField(
        default=False, help_text='"Too far" = too few pixels between the eyes, instead of a share of the frame width.',
    )
    auto_zoom = models.BooleanField(default=False, help_text='The preview zooms so the face fills the oval.')
    server_check = models.CharField(
        max_length=10, default=SERVER_CHECK_OFF,
        help_text='Server face check from one small face picture per punch: off, record (measure only) or enforce.',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_settings_face_capture_switches'

    def __str__(self) -> str:
        return (f'Face ID upgrades: hd={self.hd_camera} roi={self.roi_detect} pixel={self.pixel_gate} '
                f'zoom={self.auto_zoom} server_check={self.server_check}')
