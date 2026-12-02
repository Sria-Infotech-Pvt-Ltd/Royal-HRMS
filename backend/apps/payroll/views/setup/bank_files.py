"""
Bank file API (shadow): templates (data), a MASKED preview, generating a file and downloading it.
Templates: read payroll.view, change payroll.edit | preview and file list: payroll.view | generate and download: payroll.approve (audited, no account number in any log).
The full account number appears only inside the downloaded file.
"""
from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers

from apps.payroll.models_accounting import SlipBankFile, SlipBankTemplate
from apps.payroll.models_payroll_entry import PayrollEntry
from apps.payroll.services_salary_masters import audit
from apps.payroll.services_slip_bank import SOURCES, BankFileError, download, generate, preview, validate_template
from apps.payroll.views.setup.entries import EntryView
from apps.payroll.views.setup.shared import money_strings, page_of, refused
from core.responses import error, success


class TemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SlipBankTemplate
        fields = ['id', 'code', 'name', 'columns', 'date_format', 'file_type', 'include_header', 'file_name_pattern', 'is_active']
        read_only_fields = ['id']

    def validate_code(self, value):
        if not value.replace('-', '').replace('_', '').isalnum():
            raise serializers.ValidationError('Use letters, digits, - and _ only.')
        return value.upper()

    def validate(self, attrs):
        defaults = {'columns': [], 'date_format': '%d-%m-%Y', 'file_type': 'csv', 'file_name_pattern': 'salary_{period}_{version}.csv'}
        current = {field: getattr(self.instance, field) for field in defaults} if self.instance else defaults
        merged = {**current, **attrs}
        problems = validate_template(merged['columns'], merged['date_format'], merged['file_type'], merged['file_name_pattern'])
        if problems:
            raise serializers.ValidationError({'columns': problems[0], 'problems': problems})
        return attrs


class FileSerializer(serializers.ModelSerializer):
    template_code = serializers.CharField(source='template.code', read_only=True)
    generated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SlipBankFile
        fields = ['id', 'template_code', 'version', 'file_name', 'row_count', 'total_amount', 'excluded', 'reason', 'generated_by_name', 'created_at']

    def get_generated_by_name(self, record) -> str:
        return record.generated_by.full_name if record.generated_by_id else ''


class BankTemplateListView(EntryView):
    read_needs = ('payroll.view', 'payroll.edit')
    write_needs = ('payroll.edit',)

    def get(self, request):
        data = page_of(request, SlipBankTemplate.objects.all(), TemplateSerializer, 'Bank file templates retrieved.')
        data.data['data']['sources'] = list(SOURCES)
        return data

    def post(self, request):
        serializer = TemplateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(next(iter(serializer.errors.get('problems') or next(iter(serializer.errors.values())))) if serializer.errors else 'Invalid.', data=serializer.errors)
        template = serializer.save()
        audit(request.user, 'bank_template_created', template, {'code': template.code})
        return success('Bank file template saved.', data=TemplateSerializer(template).data, http_status=201)


class BankTemplateDetailView(EntryView):
    read_needs = ('payroll.view', 'payroll.edit')
    write_needs = ('payroll.edit',)

    def get(self, request, pk):
        return success('Bank file template retrieved.', data=TemplateSerializer(get_object_or_404(SlipBankTemplate, pk=pk)).data)

    def patch(self, request, pk):
        template = get_object_or_404(SlipBankTemplate, pk=pk)
        serializer = TemplateSerializer(template, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(next(iter(serializer.errors.get('problems') or next(iter(serializer.errors.values())))), data=serializer.errors)
        serializer.save()
        audit(request.user, 'bank_template_changed', template, {'code': template.code})
        return success('Bank file template saved.', data=TemplateSerializer(template).data)


class BankPreviewView(EntryView):
    read_needs = ('payroll.view',)

    def get(self, request, pk):
        entry = get_object_or_404(PayrollEntry, pk=pk)
        template = SlipBankTemplate.objects.filter(pk=request.query_params.get('template')).first() if request.query_params.get('template') else None
        if template is None:
            return error('Choose a template.')
        return success('Bank file preview retrieved.', data=money_strings(preview(entry, template)))


class BankFileListView(EntryView):
    read_needs = ('payroll.view',)

    def get(self, request, pk):
        return page_of(request, SlipBankFile.objects.filter(entry_id=pk).select_related('template', 'generated_by'), FileSerializer, 'Bank files retrieved.')

    write_needs = ('payroll.approve',)

    def post(self, request, pk):
        get_object_or_404(PayrollEntry, pk=pk)
        template = SlipBankTemplate.objects.filter(pk=request.data.get('template')).first() if request.data.get('template') else None
        if template is None:
            return error('Choose a template.')
        try:
            record, _content = generate(pk, template.pk, request.user, str(request.data.get('reason', '')))
        except BankFileError as exc:
            return refused(exc)
        return success('Bank file made. Download it now: it is not kept.', data=FileSerializer(record).data, http_status=201)


class BankFileDownloadView(EntryView):
    read_needs = ('payroll.approve',)

    def get(self, request, pk):
        get_object_or_404(SlipBankFile, pk=pk)
        try:
            name, content = download(pk, request.user)
        except BankFileError as exc:
            return refused(exc)
        response = HttpResponse(content, content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{name}"'
        return response
