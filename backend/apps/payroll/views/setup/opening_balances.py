"""
Opening balances API (shadow engine): import year-to-date figures at go-live (CSV or from live payroll), read the validation report, approve
(maker-checker) or cancel. Read = payroll.view/edit/approve | import and cancel a draft = payroll.edit | approve, or cancel an approved batch = payroll.approve.
"""
from __future__ import annotations

from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

from apps.payroll.models_opening_balance import OpeningBalance, OpeningBalanceBatch
from apps.payroll.services_opening_balance import BalanceError, approve_batch, cancel_batch, import_csv
from apps.payroll.services_opening_live import opening_from_live
from apps.payroll.views.setup.entries import ANY_READ, EntryView
from apps.payroll.views.setup.shared import page_of, refused
from core.permissions import has_perm
from core.responses import error, success

MAX_FILE = 5 * 1024 * 1024


class BatchSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    prepared_by_name = serializers.SerializerMethodField()

    class Meta:
        model = OpeningBalanceBatch
        fields = ['id', 'financial_year_start', 'cutover_month', 'source', 'status', 'status_display', 'file_name', 'validation', 'row_count',
                  'prepared_by_name', 'approved_at', 'cancelled_at', 'cancel_reason', 'created_at']

    def get_prepared_by_name(self, batch) -> str:
        return batch.prepared_by.full_name if batch.prepared_by_id else ''


class BalanceRowSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)

    class Meta:
        model = OpeningBalance
        fields = ['id', 'employee_code', 'taxable_earnings', 'tds_deducted', 'exemptions', 'previous_employer_income', 'previous_employer_tax']


def _cutover(value: str) -> date:
    try:
        year, month = (int(part) for part in str(value).split('-')[:2])
        return date(year, month, 1)
    except (ValueError, TypeError) as exc:
        raise BalanceError('Give the cut-over month as YYYY-MM.') from exc


class OpeningBatchListView(EntryView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        return page_of(request, OpeningBalanceBatch.objects.select_related('prepared_by'), BatchSerializer, 'Opening balance batches retrieved.')

    def post(self, request):
        try:
            fy_start, cutover = int(request.data.get('financial_year_start')), _cutover(request.data.get('cutover_month', ''))
            if request.data.get('source') == 'live':
                batch = opening_from_live(request.user, fy_start, cutover)
            else:
                upload = request.FILES.get('file')
                if upload is None:
                    raise BalanceError('Choose a CSV file.')
                if upload.size > MAX_FILE or not upload.name.lower().endswith('.csv'):
                    raise BalanceError('The file must be a .csv of at most 5 MB.')
                batch = import_csv(request.user, fy_start, cutover, upload.read().decode('utf-8-sig', errors='replace'), upload.name)
        except (TypeError, ValueError):
            return error('Give the financial year as a number, for example 2026.')
        except BalanceError as exc:
            return refused(exc)
        return success('Opening balances prepared.', data=BatchSerializer(batch).data, http_status=201)


class OpeningBatchDetailView(EntryView):
    def get(self, request, pk):
        return success('Opening balance batch retrieved.', data=BatchSerializer(get_object_or_404(OpeningBalanceBatch, pk=pk)).data)


class OpeningRowsView(EntryView):
    read_needs = ('payroll.view',)                                            # these are amounts: payroll.view only

    def get(self, request, pk):
        batch = get_object_or_404(OpeningBalanceBatch, pk=pk)
        return page_of(request, batch.rows.select_related('employee'), BalanceRowSerializer, 'Opening balances retrieved.')


class OpeningApproveView(EntryView):
    write_needs = ('payroll.approve',)

    def post(self, request, pk):
        get_object_or_404(OpeningBalanceBatch, pk=pk)
        try:
            batch = approve_batch(pk, request.user)
        except BalanceError as exc:
            return refused(exc)
        return success('Opening balances approved.', data=BatchSerializer(batch).data)


class OpeningCancelView(EntryView):
    write_needs = ('payroll.edit', 'payroll.approve')

    def post(self, request, pk):
        existing = get_object_or_404(OpeningBalanceBatch, pk=pk)
        needed = 'payroll.approve' if existing.status == OpeningBalanceBatch.STATUS_APPROVED else 'payroll.edit'
        if not has_perm(request.user, needed):
            raise PermissionDenied(f'Cancelling this batch needs the {needed} permission.')
        try:
            batch = cancel_batch(pk, request.user, str(request.data.get('reason', '')))
        except BalanceError as exc:
            return refused(exc)
        return success('Opening balances cancelled.', data=BatchSerializer(batch).data)


__all__ = ['ANY_READ']
