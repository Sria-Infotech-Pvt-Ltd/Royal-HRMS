import logging
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.utils import IntegrityError, InterfaceError as DBInterfaceError, OperationalError as DBOperationalError
from django.http import Http404, JsonResponse
from django.views.defaults import page_not_found

logger = logging.getLogger(__name__)

# DB-level constraint violations that should read as a clean validation
# error, not a raw 500 — keyed by the Postgres constraint name so the
# message can actually explain what conflicted. Falls back to a generic
# message for any IntegrityError not listed here.
_CONSTRAINT_MESSAGES = {
    'placement_position_no_overlap': 'This position already has an overlapping placement for that date range.',
    'placement_employee_no_overlap': 'This employee already has an overlapping placement for that date range.',
    'placement_effective_to_gte_from': 'The end date cannot be before the start date.',
    'position_one_chief_per_unit': 'This unit already has a chief position.',
}


def custom_exception_handler(exc, context):
    # Let DRF handle what it knows first
    response = exception_handler(exc, context)

    if response is not None:
        # Normalize DRF error shapes into our standard format
        data = response.data
        if isinstance(data, dict) and 'detail' in data:
            message = str(data['detail'])
        elif isinstance(data, list):
            message = data[0] if data else 'An error occurred.'
        elif isinstance(data, dict):
            # Field-level validation errors — flatten into message
            first_field, first_errors = next(iter(data.items()))
            first_error = first_errors[0] if isinstance(first_errors, list) else first_errors
            message = f'{first_field}: {first_error}'
        else:
            message = str(data)

        return Response({
            'status': 'error',
            'message': message,
            'data': data if isinstance(data, dict) else {},
        }, status=response.status_code)

    # Django-level errors not caught by DRF
    if isinstance(exc, Http404):
        return Response({
            'status': 'error',
            'message': 'The requested resource was not found.',
            'data': {},
        }, status=status.HTTP_404_NOT_FOUND)

    if isinstance(exc, DjangoValidationError):
        # A malformed id in the URL (letters where a UUID belongs) is Django's own wording: '"abc" is not a valid UUID.'
        # To a user that is simply "that item does not exist".
        if any('is not a valid UUID' in message for message in exc.messages):
            return Response({
                'status': 'error',
                'message': 'That item was not found. Check the link and try again.',
                'data': {},
            }, status=status.HTTP_404_NOT_FOUND)
        return Response({
            'status': 'error',
            'message': exc.messages[0] if exc.messages else 'Validation error.',
            'data': {},
        }, status=status.HTTP_400_BAD_REQUEST)

    if isinstance(exc, IntegrityError):
        # Race-safe backstop for constraints a serializer's own full_clean()
        # pre-check can still lose to under concurrent requests (TOCTOU) —
        # the DB constraint is the actual source of truth, this just makes
        # its failure readable instead of a raw 500.
        cause = exc.__cause__
        constraint_name = getattr(getattr(cause, 'diag', None), 'constraint_name', None)
        message = _CONSTRAINT_MESSAGES.get(constraint_name, 'This record conflicts with an existing one.')
        return Response({
            'status': 'error',
            'message': message,
            'data': {},
        }, status=status.HTTP_400_BAD_REQUEST)

    # OperationalError: the server refused or dropped us (out of connections, restarting). InterfaceError: the connection
    # was already closed when used ("connection already closed"). Both are passing outages, not a fault in the request.
    if isinstance(exc, (DBOperationalError, DBInterfaceError)):
        view = context.get('view')
        logger.error(
            'Database unavailable in %s: %s',
            view.__class__.__name__ if view else 'unknown view',
            str(exc),
        )
        return Response({
            'status': 'error',
            'message': 'Database is temporarily unavailable. Please try again in a moment.',
            'data': {},
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    # Truly unexpected errors — log and return generic message
    view = context.get('view')
    logger.exception(
        'Unhandled exception in %s: %s',
        view.__class__.__name__ if view else 'unknown view',
        str(exc),
    )
    return Response({
        'status': 'error',
        'message': 'An unexpected error occurred. Please try again later.',
        'data': {},
    }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def json_page_not_found(request, exception=None):
    """HTTP 404 for an address no route matches (config.urls.handler404).

    Under /api/ the usual cause is an id or token that is not the right shape, for example /api/invite/abc/ where a UUID belongs:
    no route matches, and Django answered with an HTML page, so the screen showed its own raw "Request failed with status code
    404". Answer in the API's JSON shape with a readable message instead. Every other address keeps Django's normal 404 page."""
    if request.path.startswith('/api/'):
        return JsonResponse(
            {'status': 'error', 'message': 'That item was not found. Check the link and try again.', 'data': {}},
            status=status.HTTP_404_NOT_FOUND,
        )
    return page_not_found(request, exception)
