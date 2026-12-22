from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response


def success(
    message: str,
    data: dict | list | None = None,
    http_status: int = status.HTTP_200_OK,
) -> Response:
    return Response(
        {'status': 'success', 'message': message, 'data': data if data is not None else {}},
        status=http_status,
    )


def error(
    message: str,
    data: dict | None = None,
    http_status: int = status.HTTP_400_BAD_REQUEST,
) -> Response:
    return Response(
        {'status': 'error', 'message': message, 'data': data if data is not None else {}},
        status=http_status,
    )


def validation_message(exc: Exception) -> str:
    """The plain message of a caught validation error. str() of a DRF ValidationError is the repr of its detail list
    ("[ErrorDetail(string='...', code='invalid')]"), which must never reach a user (UX-1)."""
    detail = getattr(exc, 'detail', None)
    if detail is None:
        return str(exc)
    while isinstance(detail, (list, tuple, dict)):
        if isinstance(detail, dict):
            detail = next(iter(detail.values()), '')
        else:
            detail = detail[0] if detail else ''
    return str(detail)


def first_error(serializer_errors: dict) -> str:
    """Return the first human-readable message from a DRF serializer errors dict.

    Includes the field name so callers know which field is invalid,
    e.g. "employee_id: This field is required."
    """
    for field, field_errors in serializer_errors.items():
        if isinstance(field_errors, list) and field_errors:
            item = field_errors[0]
            if isinstance(item, dict):
                result = first_error(item)
                if result != 'Validation error.':
                    return result
            else:
                return f'{field}: {item}'
        if isinstance(field_errors, str):
            return f'{field}: {field_errors}'
        if isinstance(field_errors, dict):
            result = first_error(field_errors)
            if result != 'Validation error.':
                return result
    return 'Validation error.'


def get_client_ip(request) -> str:
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR') or '0.0.0.0'
