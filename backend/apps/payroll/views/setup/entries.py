"""
Payroll Entry API (shadow): check before, create, run in the background, watch progress, see errors, submit (maker-checker), cancel.

Who may do what:  read = payroll.view, payroll.edit or payroll.approve | create, run, retry, validate = payroll.edit
                  submit = payroll.approve (and never the preparer: the service refuses) | cancel = payroll.edit or payroll.approve
                  money totals = payroll.view only (an approver without it sees counts, never amounts).
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from apps.payroll.models_payroll_entry import PayrollEntry, PayrollEntryEmployee
from apps.payroll.serializers_entries import (
    EntryCancelSerializer, EntryErrorSerializer, EntryRequestSerializer, EntryRunSerializer, EntrySubmitSerializer,
    PayrollEntrySerializer,
)
from apps.payroll.services_salary_masters import MastersError
from apps.payroll.services_payroll_entry import EntryError, EntryPermissionError, claim_for_run, create_entry, entry_employees
from apps.payroll.services_payroll_entry_actions import cancel_entry, entry_summary, submit_entry
from apps.payroll.services_payroll_entry_report import validation_report
from apps.payroll.tasks import run_payroll_entry
from apps.payroll.views.setup.shared import SetupView, invalid, page_of, refused
from core.employee_order import employee_id_order
from core.permissions import has_perm
from core.responses import success

logger = logging.getLogger(__name__)

ANY_READ = ('payroll.view', 'payroll.edit', 'payroll.approve')


class EntryView(SetupView):
    """Base: `needs` lists the permissions of which ONE is enough for the request's method."""

    permission_classes = [IsAuthenticated]
    read_needs = ANY_READ
    write_needs = ('payroll.edit',)

    def initial(self, request, *args, **kwargs):
        super(SetupView, self).initial(request, *args, **kwargs)        # skip SetupView's own check; this view has its own rules
        needs = self.read_needs if request.method in ('GET', 'HEAD', 'OPTIONS') else self.write_needs
        if not any(has_perm(request.user, code) for code in needs):
            raise PermissionDenied('You do not have permission to perform this action.')


def _entry_data(request, entry) -> dict:
    data = PayrollEntrySerializer(entry).data
    if has_perm(request.user, 'payroll.view'):
        data['summary'] = entry_summary(entry)
    return data


def _start_in_background(entry) -> None:
    """Queue the run once the claim is committed, so the worker always sees the entry as "creating"."""
    transaction.on_commit(lambda: run_payroll_entry.delay(str(entry.pk)))


class EntryListView(EntryView):
    def get(self, request):
        entries = PayrollEntry.objects.select_related('prepared_by')
        if request.query_params.get('status'):
            entries = entries.filter(status=request.query_params['status'])
        return page_of(request, entries, PayrollEntrySerializer, 'Payroll entries retrieved.')

    def post(self, request):
        serializer = EntryRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        filters = {key: data.get(key, '') for key in ('branch', 'department', 'designation')}
        try:
            entry = create_entry(request.user, data['period_start'], data['period_end'], filters, data.get('posting_date'))
        except EntryError as exc:
            return refused(exc)
        return success('Payroll entry created.', data=_entry_data(request, entry), http_status=201)


class EntryValidateView(EntryView):
    """POST: the pre-run report for these dates and filters. Creates nothing."""

    def post(self, request):
        serializer = EntryRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        filters = {key: data.get(key, '') for key in ('branch', 'department', 'designation')}
        employees = entry_employees(data['period_start'], data['period_end'], filters)
        return success('Pre-run report ready.', data=validation_report(employees, data['period_start'], data['period_end']))


class EntryDetailView(EntryView):
    def get(self, request, pk):
        entry = get_object_or_404(PayrollEntry.objects.select_related('prepared_by'), pk=pk)
        return success('Payroll entry retrieved.', data=_entry_data(request, entry))


class EntryErrorsView(EntryView):
    """GET: the employees that failed (code and reason), a page at a time."""

    def get(self, request, pk):
        entry = get_object_or_404(PayrollEntry, pk=pk)
        failed = entry.employees.filter(status=PayrollEntryEmployee.STATUS_FAILED).select_related('employee').order_by(*employee_id_order('employee'))
        return page_of(request, failed, EntryErrorSerializer, 'Failed employees retrieved.')


class EntryRunView(EntryView):
    """POST: start (or resume, or retry the failed of) slip creation in the background."""

    def post(self, request, pk):
        serializer = EntryRunSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        get_object_or_404(PayrollEntry, pk=pk)
        try:
            with transaction.atomic():
                entry = claim_for_run(pk, request.user, serializer.validated_data['retry_failed'])
                _start_in_background(entry)
        except EntryError as exc:
            return refused(exc)
        entry.refresh_from_db()
        return success('Slip creation started.', data=_entry_data(request, entry), http_status=202)


class EntrySubmitView(EntryView):
    write_needs = ('payroll.approve',)

    def post(self, request, pk):
        serializer = EntrySubmitSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        get_object_or_404(PayrollEntry, pk=pk)
        try:
            entry = submit_entry(pk, request.user, serializer.validated_data['acknowledge_failed'])
        except MastersError as exc:                                      # includes EntryError and accounting refusals (missing accounts)
            return refused(exc)
        return success('Payroll entry submitted.', data=_entry_data(request, entry))


class EntryCancelView(EntryView):
    write_needs = ('payroll.edit', 'payroll.approve')

    def post(self, request, pk):
        serializer = EntryCancelSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        get_object_or_404(PayrollEntry, pk=pk)
        try:
            entry = cancel_entry(pk, request.user, serializer.validated_data['reason'])
        except EntryPermissionError as exc:
            raise PermissionDenied(exc.problems[0])
        except MastersError as exc:
            return refused(exc)
        return success('Payroll entry cancelled.', data=_entry_data(request, entry))
