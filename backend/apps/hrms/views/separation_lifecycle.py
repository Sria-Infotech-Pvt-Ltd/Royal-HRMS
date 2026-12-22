"""
HR actions on the employment-separation lifecycle (apps/hrms/services_separation.py).

GET/PUT  /api/separation/settings/                          automatic separation (company)
GET      /api/separation/backlog/                           past last working day, not separated
POST     /api/separation/requests/<id>/process/             HR separates a backlog case
POST     /api/separation/requests/<id>/withdraw/            {"reason"}
POST     /api/separation/requests/<id>/last-working-day/    {"new_date", "reason"}

Withdraw / change date / process need separation.approve (Termination and Absconding
also need separation.terminate), the employee in the actor's branch, and never one's
own separation. Settings need settings.edit.
"""
from __future__ import annotations

import logging

from django.conf import settings as django_settings
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import has_perm
from core.responses import error, success

from ..models import HR_INITIATED_SEPARATION_TYPES, SEP_APPROVED, SeparationRequest, SeparationSettings
from ..services_separation import (
    SeparationError, auto_separation_from, backlog_queryset, backlog_row, change_last_working_day,
    separate_employee, withdraw,
)

logger = logging.getLogger(__name__)
_DENIED = 'Permission denied.'


def _outside_branch(user, employee) -> bool:
    from .separation import _outside_branch as outside
    return outside(user, employee)


def can_manage(user, sep_request) -> bool:
    if not user or not getattr(user, 'is_authenticated', False) or sep_request.employee_id == user.id:
        return False
    if not (has_perm(user, 'separation.approve') or has_perm(user, 'settings.edit')):
        return False
    if sep_request.separation_type in HR_INITIATED_SEPARATION_TYPES and not (
            has_perm(user, 'separation.terminate') or has_perm(user, 'settings.edit')):
        return False
    return not _outside_branch(user, sep_request.employee)


def lifecycle_actions(user, sep_request) -> dict:
    allowed = (sep_request.status == SEP_APPROVED and not sep_request.separated_at
               and can_manage(user, sep_request))
    # From the last working day itself (HR decides when on that day), not only the day after.
    due = sep_request.proposed_last_working_day <= timezone.localdate()
    return {'withdraw': allowed, 'change_last_working_day': allowed, 'process_separation': allowed and due}


def _get(request, request_id):
    sep_request = SeparationRequest.objects.select_related('employee').filter(pk=request_id).first()
    if sep_request is None or not can_manage(request.user, sep_request):
        return None, error('Separation request not found.', http_status=status.HTTP_404_NOT_FOUND)
    return sep_request, None


def _out(request, sep_request):
    from ..serializers import SeparationRequestSerializer
    sep_request.refresh_from_db()
    return SeparationRequestSerializer(sep_request, context={'request': request}).data


class SeparationSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def _data(self):
        row = SeparationSettings.get()
        return {
            'auto_separation_from': row.auto_separation_from.isoformat() if row.auto_separation_from else None,
            'server_allowed': bool(getattr(django_settings, 'AUTO_SEPARATION_ALLOWED', False)),
            'active': auto_separation_from() is not None,
        }

    def get(self, request):
        if not (has_perm(request.user, 'settings.edit') or has_perm(request.user, 'separation.approve')):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('Separation settings retrieved.', self._data())

    def put(self, request):
        from apps.accounts.models import AuditLog
        if not has_perm(request.user, 'settings.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        raw = request.data.get('auto_separation_from') if isinstance(request.data, dict) else None
        new = None
        if raw not in (None, ''):
            new = parse_date(str(raw)) if isinstance(raw, str) else None
            if new is None:
                return error('Enter a valid date (YYYY-MM-DD).')
            if not getattr(django_settings, 'AUTO_SEPARATION_ALLOWED', False):
                return error('Automatic separation is not yet available on this server.',
                             http_status=status.HTTP_409_CONFLICT)
            if new < timezone.localdate():
                return error('The start date cannot be in the past. Separations whose last working day '
                             'has already passed are processed by HR from the backlog.')
        row = SeparationSettings.get()
        old = row.auto_separation_from
        row.auto_separation_from = new
        row.updated_by = request.user
        row.save()
        AuditLog.objects.create(
            user=request.user, action='separation_settings_updated', module='separation', object_id='1',
            changes={'auto_separation_from': {'old': old.isoformat() if old else None,
                                              'new': new.isoformat() if new else None}},
        )
        return success('Separation settings saved.', self._data())


class SeparationBacklogView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not (has_perm(request.user, 'separation.approve') or has_perm(request.user, 'settings.edit')):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        rows = [backlog_row(r) for r in backlog_queryset() if can_manage(request.user, r)]
        return success('Separation backlog retrieved.', rows)


class SeparationProcessView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, request_id: str):
        sep_request, err = _get(request, request_id)
        if err:
            return err
        if request.data.get('confirm') is not True:
            return error('Confirm to separate this employee.')
        if sep_request.status != SEP_APPROVED or sep_request.separated_at:
            return error('Only an approved separation that has not been processed can be processed.')
        if sep_request.proposed_last_working_day > timezone.localdate():
            return error('The employee can be separated from the last working day onwards.')
        summary = separate_employee(sep_request, actor=request.user)
        if summary is None:
            return error('This separation has already been processed.')
        return success('Employee separated.', {'request': _out(request, sep_request), 'summary': summary})


class SeparationWithdrawView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, request_id: str):
        sep_request, err = _get(request, request_id)
        if err:
            return err
        try:
            withdraw(sep_request, request.user, request.data.get('reason', ''))
        except SeparationError as exc:
            return error(str(exc))
        return success('Separation withdrawn.', _out(request, sep_request))


class SeparationChangeDateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, request_id: str):
        sep_request, err = _get(request, request_id)
        if err:
            return err
        raw = request.data.get('new_date')
        new_date = parse_date(raw) if isinstance(raw, str) else None
        if new_date is None:
            return error('Enter a valid last working day (YYYY-MM-DD).')
        try:
            change_last_working_day(sep_request, request.user, new_date, request.data.get('reason', ''))
        except SeparationError as exc:
            return error(str(exc))
        return success('Last working day changed.', _out(request, sep_request))
