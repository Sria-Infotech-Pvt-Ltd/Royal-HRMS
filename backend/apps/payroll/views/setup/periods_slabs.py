"""Payroll periods and income tax slabs (list, create, read, change), plus the live formula check used by the screens."""
from __future__ import annotations

from django.shortcuts import get_object_or_404

from apps.payroll.formula_engine import FormulaError, compile_formula
from apps.payroll.models_payroll_period import PayrollPeriod
from apps.payroll.models_tax_year import TaxYearConfig
from apps.payroll.serializers_masters import PayrollPeriodSerializer
from apps.payroll.serializers_tax_slab import TaxSlabSerializer
from apps.payroll.services_salary_masters import audit
from apps.payroll.structure_rules import BASE_CONTEXT_NAMES
from apps.payroll.views.setup.shared import SetupView, invalid, page_of
from core.responses import error, success


class PayrollPeriodListView(SetupView):
    def get(self, request):
        return page_of(request, PayrollPeriod.objects.all(), PayrollPeriodSerializer, 'Payroll periods retrieved.')

    def post(self, request):
        serializer = PayrollPeriodSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        if PayrollPeriod.objects.filter(start_date__lte=data['end_date'], end_date__gte=data['start_date'], is_active=True).exists():
            return error('This period overlaps an existing payroll period.', data={'start_date': 'Overlaps another period.'})
        period = serializer.save(created_by=request.user)
        audit(request.user, 'payroll_period_created', period, {'name': period.name})
        return success('Payroll period created.', data=PayrollPeriodSerializer(period).data, http_status=201)


class PayrollPeriodDetailView(SetupView):
    def get(self, request, pk):
        return success('Payroll period retrieved.', data=PayrollPeriodSerializer(get_object_or_404(PayrollPeriod, pk=pk)).data)

    def patch(self, request, pk):
        period = get_object_or_404(PayrollPeriod, pk=pk)
        serializer = PayrollPeriodSerializer(period, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(serializer)
        return success('Payroll period saved.', data=PayrollPeriodSerializer(serializer.save()).data)


class TaxSlabListView(SetupView):
    def get(self, request):
        slabs = TaxYearConfig.objects.select_related('regime').order_by('-financial_year_start', 'regime__code')
        return page_of(request, slabs, TaxSlabSerializer, 'Income tax slabs retrieved.')

    def post(self, request):
        serializer = TaxSlabSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        slab = serializer.save()
        audit(request.user, 'income_tax_slab_created', slab, {'regime': slab.regime.code, 'financial_year_start': slab.financial_year_start})
        return success('Income tax slab created.', data=TaxSlabSerializer(slab).data, http_status=201)


class TaxSlabDetailView(SetupView):
    def get(self, request, pk):
        return success('Income tax slab retrieved.', data=TaxSlabSerializer(get_object_or_404(TaxYearConfig, pk=pk)).data)

    def patch(self, request, pk):
        slab = get_object_or_404(TaxYearConfig, pk=pk)
        serializer = TaxSlabSerializer(slab, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(serializer)
        slab = serializer.save()
        audit(request.user, 'income_tax_slab_changed', slab, {'fields': sorted(request.data.keys())})
        return success('Income tax slab saved.', data=TaxSlabSerializer(slab).data)


class FormulaCheckView(SetupView):
    """POST {"expression": "...", "known": ["BASIC", ...]} -> whether it parses and which names it uses that are unknown.
    Read-only, so it only needs payroll.view even though it is a POST."""

    post_only_reads = True

    def post(self, request):
        expression = str(request.data.get('expression') or '')
        known = {str(name) for name in (request.data.get('known') or []) if isinstance(name, str)} | BASE_CONTEXT_NAMES
        try:
            names = compile_formula(expression).names
        except FormulaError as exc:
            return success('Not valid.', data={'is_valid': False, 'problem': exc.message, 'unknown_names': []})
        unknown = sorted(names - known)
        problem = f'Not known here: {", ".join(unknown)}.' if unknown else ''
        return success('Checked.', data={'is_valid': not unknown, 'problem': problem, 'unknown_names': unknown})
