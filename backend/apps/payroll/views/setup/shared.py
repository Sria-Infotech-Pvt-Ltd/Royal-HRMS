"""Shared pieces for the Payroll setup API: who may read and change it, list pages, and error replies."""
from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, first_error, success

READ_PERMISSION = 'payroll.view'
WRITE_PERMISSION = 'payroll.edit'


class SetupView(APIView):
    """Reading needs payroll.view, changing needs payroll.edit (Payroll Admin)."""

    permission_classes = [IsAuthenticated]
    # True for a POST that only reads (e.g. checking a formula): it then needs payroll.view, not payroll.edit.
    post_only_reads = False

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        is_read = request.method in ('GET', 'HEAD', 'OPTIONS') or (request.method == 'POST' and self.post_only_reads)
        needed = READ_PERMISSION if is_read else WRITE_PERMISSION
        if not has_perm(request.user, needed):
            raise PermissionDenied('You do not have permission to perform this action.')


def page_of(request, queryset, serializer_class, message: str):
    page_obj, paginator = paginate(queryset, request)
    return success(message, data=paginated_data(paginator, page_obj, serializer_class(page_obj.object_list, many=True).data))


def invalid(serializer):
    return error(first_error(serializer.errors), data=serializer.errors)


def refused(exc):
    """A MastersError as a 400 whose data lists every problem, so the screen can show them all."""
    return error(exc.problems[0] if len(exc.problems) == 1 else 'This cannot be done yet. See the problems listed.',
                 data={'problems': exc.problems}, http_status=status.HTTP_400_BAD_REQUEST)


def money_strings(value):
    """Decimals in a nested structure as strings with two places ("54230.30"), so a screen never shows 54230.3 or 28200."""
    from decimal import Decimal
    if isinstance(value, Decimal):
        return f'{value:.2f}'
    if isinstance(value, dict):
        return {key: money_strings(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [money_strings(item) for item in value]
    return value
