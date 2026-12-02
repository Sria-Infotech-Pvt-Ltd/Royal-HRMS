"""
Income tax inputs (shadow engine): previous employer income, exemption proofs (employee submits, HR reviews) and the tax computation sheet.

  previous employer income   read payroll.view, write payroll.edit
  proofs                     the employee submits their own; reviewing needs tax_declarations.approve (the existing HR permission)
  tax sheet                  payroll.view, or the employee the slip belongs to; nobody else
"""
from __future__ import annotations

from decimal import Decimal

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.payroll.models import EmployeeTaxDeclaration, TaxProofSubmission
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.models_tax_previous import PreviousEmployerIncome
from apps.payroll.models_tax_declaration import TaxDeclarationWindow
from apps.payroll.services_salary_masters import MastersError, audit
from apps.payroll.services_slip_tax import year_position
from apps.payroll.services_tax_inputs import override_regime, review_proof, save_previous_income, submit_proof
from apps.payroll.views.setup.shared import SetupView, invalid, page_of, refused
from core.permissions import has_perm
from core.responses import error, success


class PreviousIncomeSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)

    class Meta:
        model = PreviousEmployerIncome
        fields = ['id', 'employee_code', 'employee_name', 'financial_year_start', 'income', 'tax_deducted', 'note', 'updated_at']


class PreviousIncomeRequest(serializers.Serializer):
    employee = serializers.UUIDField()
    financial_year_start = serializers.IntegerField(min_value=2000, max_value=2200)
    income = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0'))
    tax_deducted = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0'), default=Decimal('0'))
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)


class PreviousIncomeView(SetupView):
    def get(self, request):
        rows = PreviousEmployerIncome.objects.select_related('employee')
        if request.query_params.get('employee'):
            rows = rows.filter(employee__employee_id=request.query_params['employee'])
        return page_of(request, rows, PreviousIncomeSerializer, 'Previous employer income retrieved.')

    def post(self, request):
        serializer = PreviousIncomeRequest(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        employee = User.objects.filter(pk=data['employee']).first()
        if employee is None:
            return error('Employee not found.', data={'employee': 'Not found.'})
        try:
            record = save_previous_income(employee, data['financial_year_start'], data['income'], data['tax_deducted'], data.get('note', ''), request.user)
        except MastersError as exc:
            return refused(exc)
        return success('Previous employer income saved.', data=PreviousIncomeSerializer(record).data, http_status=201)


class ProofSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='declaration.employee.employee_id', read_only=True)
    employee_name = serializers.CharField(source='declaration.employee.full_name', read_only=True)
    financial_year_start = serializers.IntegerField(source='declaration.financial_year_start', read_only=True)

    class Meta:
        model = TaxProofSubmission
        fields = ['id', 'employee_code', 'employee_name', 'financial_year_start', 'section_code', 'declared_amount', 'approved_amount',
                  'status', 'remarks', 'reviewed_at']


class MyProofRequest(serializers.Serializer):
    section_code = serializers.CharField(max_length=20)
    declared_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0'))


class MyProofsView(APIView):
    """POST /payroll/tax-declarations/me/proofs/ - the employee puts a proof forward for their own current declaration."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = MyProofRequest(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        fy_start = year_position(timezone.localdate()).financial_year_start
        declaration, _ = EmployeeTaxDeclaration.objects.get_or_create(employee=request.user, financial_year_start=fy_start)
        try:
            proof = submit_proof(declaration, data['section_code'], data['declared_amount'], request.user)
        except MastersError as exc:
            return refused(exc)
        return success('Proof submitted for review.', data=ProofSerializer(proof).data, http_status=201)


class _ReviewerView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not has_perm(request.user, 'tax_declarations.approve'):
            raise PermissionDenied('You do not have permission to review tax proofs.')


class ProofQueueView(_ReviewerView):
    def get(self, request):
        proofs = TaxProofSubmission.objects.select_related('declaration__employee')
        if request.query_params.get('status'):
            proofs = proofs.filter(status=request.query_params['status'])
        return page_of(request, proofs.order_by('created_at'), ProofSerializer, 'Tax proofs retrieved.')


class ProofReviewView(_ReviewerView):
    """POST .../approve/ or .../reject/ (the URL picks the action); approve may give a lower approved_amount, reject needs remarks."""
    approve = True

    def post(self, request, pk):
        proof = get_object_or_404(TaxProofSubmission.objects.select_related('declaration__employee'), pk=pk)
        raw = request.data.get('approved_amount')
        try:
            amount = Decimal(str(raw)) if raw not in (None, '') else None
            proof = review_proof(proof, request.user, self.approve, amount, str(request.data.get('remarks', '')))
        except (MastersError, ArithmeticError) as exc:
            return refused(exc) if isinstance(exc, MastersError) else error('Enter the approved amount as a number.')
        return success('Proof approved.' if self.approve else 'Proof rejected.', data=ProofSerializer(proof).data)


class TaxSheetView(APIView):
    """GET /payroll/tax-sheets/<slip id>/ - the tax computation behind one slip. payroll.view or the slip's own employee only."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        slip = get_object_or_404(SalarySlip.objects.select_related('employee'), pk=pk)
        if slip.employee_id != request.user.pk and not has_perm(request.user, 'payroll.view'):
            raise PermissionDenied('You do not have permission to view this tax computation.')
        if not slip.tax_sheet:
            return error('This slip has no tax computation (its structure has no income tax component).', http_status=404)
        return success('Tax computation retrieved.', data={'employee_code': slip.employee.employee_id, 'period_start': slip.period_start,
                                                          'period_end': slip.period_end, 'is_shadow': slip.is_shadow, 'sheet': slip.tax_sheet})


class TaxWindowSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxDeclarationWindow
        fields = ['id', 'financial_year_start', 'declaration_open_from', 'declaration_open_to', 'proof_open_from', 'proof_open_to',
                  'regime_lock_date', 'is_active']
        read_only_fields = ['id']
        extra_kwargs = {'regime_lock_date': {'required': False, 'allow_null': True}}

    def validate(self, attrs):
        for opens, closes in (('declaration_open_from', 'declaration_open_to'), ('proof_open_from', 'proof_open_to')):
            if attrs[opens] > attrs[closes]:
                raise serializers.ValidationError({closes: 'The closing date is before the opening date.'})
        return attrs


class TaxWindowView(SetupView):
    """Declaration window, proof cut-off and regime lock date, one row per financial year (the whole company)."""

    def get(self, request):
        return page_of(request, TaxDeclarationWindow.objects.filter(legal_entity__isnull=True), TaxWindowSerializer, 'Tax declaration windows retrieved.')

    def post(self, request):
        serializer = TaxWindowSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = dict(serializer.validated_data)
        year = data.pop('financial_year_start')
        window, created = TaxDeclarationWindow.objects.update_or_create(financial_year_start=year, legal_entity=None, defaults=data)
        audit(request.user, 'tax_window_saved', window, {'financial_year_start': year})
        return success('Tax declaration window saved.', data=TaxWindowSerializer(window).data, http_status=201 if created else 200)


class RegimeOverrideRequest(serializers.Serializer):
    employee = serializers.UUIDField()
    financial_year_start = serializers.IntegerField(min_value=2000, max_value=2200)
    tax_regime = serializers.ChoiceField(choices=['old', 'new'])
    reason = serializers.CharField(max_length=300, allow_blank=True)


class RegimeOverrideView(APIView):
    """POST /payroll/setup/tax-regime-override/ - payroll.approve changes a regime after the lock date, with a mandatory reason (audited)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not has_perm(request.user, 'payroll.approve'):
            raise PermissionDenied('Overriding the tax regime lock needs the payroll.approve permission.')
        serializer = RegimeOverrideRequest(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        employee = User.objects.filter(pk=data['employee']).first()
        if employee is None:
            return error('Employee not found.', data={'employee': 'Not found.'})
        try:
            declaration = override_regime(employee, data['financial_year_start'], data['tax_regime'], data['reason'], request.user)
        except MastersError as exc:
            return refused(exc)
        return success('Tax regime changed.', data={'employee_code': employee.employee_id, 'tax_regime': declaration.tax_regime})
