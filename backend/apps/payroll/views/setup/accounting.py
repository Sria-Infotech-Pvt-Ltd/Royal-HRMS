"""
Accounting API (shadow): GL mapping, the accrual / payment journals of a submitted entry, reversal, export and reconciliation.
Read (mapping, journals, export, reconciliation) = payroll.view | change a mapping = payroll.edit | post, reverse = payroll.approve.
"""
from __future__ import annotations

import re

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers

from apps.payroll.models import GLMapping
from apps.payroll.models_accounting import PayrollJournal
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_payroll_entry import PayrollEntry
from apps.payroll.services_accounting import (
    AccountingError, account_for, entry_slips, missing_accounts, post_accrual, post_payment, reverse_journal,
)
from apps.payroll.services_journal_export import ADAPTERS, export_journal
from apps.payroll.services_reconciliation import reconcile
from apps.payroll.services_salary_masters import audit
from apps.payroll.services_salary_slip import DEDUCTION_CATEGORIES as DEDUCTION_GROUPS
from apps.payroll.views.setup.entries import EntryView
from apps.payroll.views.setup.shared import money_strings, page_of, refused
from core.pagination import paginate, paginated_data
from core.responses import error, success

ACCOUNT_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._:/-]{0,39}$')


class LineSerializer(serializers.Serializer):
    account_code = serializers.CharField()
    cost_centre = serializers.CharField()
    debit = serializers.DecimalField(max_digits=16, decimal_places=2)
    credit = serializers.DecimalField(max_digits=16, decimal_places=2)
    narration = serializers.CharField()


class JournalSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source='get_kind_display', read_only=True)
    entry_period = serializers.SerializerMethodField()
    posted_by_name = serializers.SerializerMethodField()
    lines = LineSerializer(many=True, read_only=True)

    class Meta:
        model = PayrollJournal
        fields = ['id', 'entry', 'entry_period', 'kind', 'kind_display', 'status', 'reference', 'posting_date', 'group_by', 'total_debit', 'total_credit',
                  'reason', 'is_shadow', 'posted_by_name', 'last_exported_at', 'created_at', 'lines']

    def get_entry_period(self, journal) -> str:
        return f'{journal.entry.period_start} to {journal.entry.period_end}'

    def get_posted_by_name(self, journal) -> str:
        return journal.posted_by.full_name if journal.posted_by_id else ''


class MappingRequest(serializers.Serializer):
    component_code = serializers.CharField(max_length=40)
    account_code = serializers.CharField(max_length=40, allow_blank=True)

    def validate_account_code(self, value):
        value = value.strip()
        if value and not ACCOUNT_PATTERN.match(value):
            raise serializers.ValidationError('Use letters, digits, space and . _ : / - only (up to 40 characters).')
        return value


class GlMappingView(EntryView):
    """GET: every component that can appear on a slip with its account (and whether one is missing). POST: set or clear one account."""
    read_needs = ('payroll.view', 'payroll.edit')
    write_needs = ('payroll.edit',)

    def get(self, request):
        mappings = {row.component_code: row for row in GLMapping.objects.filter(is_active=True, legal_entity__isnull=True)}
        components = PayComponent.objects.filter(status='published', is_active=True, is_statistical=False).order_by('category', 'code')
        rows = []
        for component in components:
            group = 'deduction' if component.category in DEDUCTION_GROUPS else 'earning'
            account = account_for(mappings.get(component.code), group)
            rows.append({'component_code': component.code, 'name': component.name, 'group': group, 'account_code': account, 'is_missing': not account,
                         'account_kind': 'liability' if group == 'deduction' else 'expense'})
        page, paginator = paginate(rows, request)
        return success('GL mapping retrieved.', data=paginated_data(paginator, page, list(page.object_list)))

    def post(self, request):
        serializer = MappingRequest(data=request.data)
        if not serializer.is_valid():
            return error(next(iter(serializer.errors.values()))[0], data=serializer.errors)
        data = serializer.validated_data
        component = PayComponent.objects.filter(code=data['component_code']).first()
        if component is None:
            return error('That component does not exist.', data={'component_code': 'Not found.'})
        group = 'deduction' if component.category in DEDUCTION_GROUPS else 'earning'
        mapping, _ = GLMapping.objects.get_or_create(component_code=component.code, legal_entity=None, defaults={'debit_account_code': '', 'credit_account_code': ''})
        if group == 'earning':
            mapping.debit_account_code = data['account_code']
        else:
            mapping.credit_account_code = data['account_code']
        mapping.is_active = True
        mapping.save()
        audit(request.user, 'gl_mapping_saved', mapping, {'component': component.code, 'cleared': not data['account_code']})
        return success('Account saved.', data={'component_code': component.code, 'account_code': data['account_code']})


class JournalListView(EntryView):
    def get(self, request):
        journals = PayrollJournal.objects.select_related('entry', 'posted_by').prefetch_related('lines')
        if request.query_params.get('entry'):
            journals = journals.filter(entry_id=request.query_params['entry'])
        return page_of(request, journals, JournalSerializer, 'Journals retrieved.')


class JournalActionView(EntryView):
    """POST .../entries/<id>/accrual/ or .../payment/ posts that journal; the entry must be submitted and mapped."""
    write_needs = ('payroll.approve',)
    kind = 'accrual'

    def post(self, request, pk):
        get_object_or_404(PayrollEntry, pk=pk)
        try:
            journal = post_accrual(pk, request.user) if self.kind == 'accrual' else post_payment(pk, request.user)
        except AccountingError as exc:
            return refused(exc)
        return success(f'The {self.kind} journal was posted.', data=JournalSerializer(journal).data, http_status=201)


class JournalReverseView(EntryView):
    write_needs = ('payroll.approve',)

    def post(self, request, pk):
        get_object_or_404(PayrollJournal, pk=pk)
        try:
            reversal = reverse_journal(pk, request.user, str(request.data.get('reason', '')))
        except AccountingError as exc:
            return refused(exc)
        return success('The journal was reversed.', data=JournalSerializer(reversal).data, http_status=201)


class JournalExportView(EntryView):
    """GET .../journals/<id>/export/?format_key=csv|json (not ?format: DRF reserves it)."""
    read_needs = ('payroll.view',)

    def get(self, request, pk):
        journal = get_object_or_404(PayrollJournal, pk=pk)
        key = request.query_params.get('as', 'csv')
        if key not in ADAPTERS:
            return error(f'Unknown format. Use one of: {", ".join(ADAPTERS)}.')
        name, content_type, content = export_journal(journal, key, request.user)
        response = HttpResponse(content, content_type=content_type)
        response['Content-Disposition'] = f'attachment; filename="{name}"'
        return response


class AccountingStatusView(EntryView):
    """GET .../entries/<id>/accounting/: what is missing before posting, the journals so far and the reconciliation."""
    read_needs = ('payroll.view',)

    def get(self, request, pk):
        entry = get_object_or_404(PayrollEntry, pk=pk)
        journals = PayrollJournal.objects.filter(entry=entry).select_related('entry', 'posted_by')
        slips = list(entry_slips(entry))
        return success('Accounting status retrieved.', data={
            'missing': missing_accounts(slips) if slips else [], 'journals': JournalSerializer(journals, many=True).data, 'reconciliation': money_strings(reconcile(entry)),
        })
