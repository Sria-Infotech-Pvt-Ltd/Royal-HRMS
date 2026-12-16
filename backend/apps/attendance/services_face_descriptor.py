"""
Basic checks on the main face descriptor (the list of numbers) that a browser or the mobile app submits.

Registration and every punch used to accept ANY list of numbers: NaN, infinity, an all-zero vector or one with absurd
values got stored (or compared) as if it were a face. The checks here reject those before anything is stored or matched.

What this does NOT prove: that the numbers came from a live face. The server never sees the picture unless the server
face check (services_face_server_check) is switched on. These are plausibility checks on the data only.

FACE_EMBEDDING_DIMENSION (default 0 = any length) can be set to the model's real length (128 for face-api.js's
recognition net) once confirmed for every client, so a descriptor of the wrong size is refused at the door instead of being
counted as a failed match later.
"""
from __future__ import annotations

import math
from typing import Optional

from django.conf import settings
from rest_framework import serializers

MAX_DESCRIPTOR_LENGTH = 1024
# face-api.js descriptors stay well inside +-2; this limit only exists to refuse obviously fabricated values.
MAX_DESCRIPTOR_VALUE = 10.0

INVALID_MESSAGE = 'The face data could not be read. Please capture your face again.'


def expected_dimension() -> int:
    return int(getattr(settings, 'FACE_EMBEDDING_DIMENSION', 0) or 0)


def descriptor_problem(values) -> Optional[str]:
    """None when the descriptor is plausible, otherwise a short reason for the log (never shown with the values)."""
    if not isinstance(values, (list, tuple)) or not values:
        return 'empty'
    if len(values) > MAX_DESCRIPTOR_LENGTH:
        return 'too long'
    dimension = expected_dimension()
    if dimension and len(values) != dimension:
        return f'length {len(values)}, expected {dimension}'
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return 'not a finite number'
        if abs(value) > MAX_DESCRIPTOR_VALUE:
            return 'value out of range'
    if not any(value != 0 for value in values):
        return 'all zero'
    return None


def validate_descriptor(values):
    """Serializer hook: raises a ValidationError with a user-facing message, else returns the values unchanged."""
    if descriptor_problem(values) is not None:
        raise serializers.ValidationError(INVALID_MESSAGE)
    return values
