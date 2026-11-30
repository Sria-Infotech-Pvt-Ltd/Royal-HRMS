"""Serializers for Payroll setup (new engine): components, structures, assignments, payroll periods and tax slabs."""
from __future__ import annotations

import re
from decimal import Decimal

from rest_framework import serializers

from apps.payroll.formula_engine import FormulaError, compile_formula
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.models_payroll_period import PayrollPeriod
from apps.payroll.models_tax_year import TaxYearConfig
from apps.payroll.period_dates import sub_periods
from apps.payroll.structure_rules import BASE_CONTEXT_NAMES

ABBREVIATION_PATTERN = re.compile(r'^[A-Z][A-Z0-9_]{0,39}$')


def plain_number(value) -> str:
    """A Decimal as plain digits without trailing zeros or exponent: 10, 0.5, 4 (never 1E+1 or 4.000)."""
    text = format(Decimal(str(value)).normalize(), 'f')
    return '0' if text in ('-0', '') else text


class PlainDecimalField(serializers.DecimalField):
    """Validated like a DecimalField, shown as a plain number (the screen and exports never see 0.0000 or 1E+1)."""

    def to_representation(self, value):
        return None if value is None else plain_number(value)


def _checked_expression(value: str, label: str) -> str:
    value = (value or '').strip()
    if value:
        try:
            compile_formula(value)
        except FormulaError as exc:
            raise serializers.ValidationError(f'{label}: {exc.message}') from exc
    return value


class ComponentSerializer(serializers.ModelSerializer):
    abbreviation = serializers.CharField(source='code', max_length=40)
    type = serializers.CharField(source='category')
    default_amount = PlainDecimalField(source='default_value', max_digits=12, decimal_places=4, required=False, allow_null=True)
    is_tax_applicable = serializers.BooleanField(source='is_taxable', required=False)
    amount_based_on_formula = serializers.SerializerMethodField()
    round_to_nearest_integer = serializers.SerializerMethodField()

    class Meta:
        model = PayComponent
        fields = (
            'id', 'abbreviation', 'name', 'payslip_label', 'description', 'type', 'calculation_method', 'formula', 'condition',
            'default_amount', 'amount_based_on_formula', 'depends_on_payment_days', 'is_tax_applicable', 'is_statistical',
            'variable_based_on_taxable_salary', 'rounding_mode', 'rounding_step', 'round_to_nearest_integer',
            'gl_account_code', 'display_order', 'is_active', 'status', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'status', 'created_at', 'updated_at')

    def get_amount_based_on_formula(self, obj) -> bool:
        return obj.calculation_method == PayComponent.METHOD_FORMULA

    def get_round_to_nearest_integer(self, obj) -> bool:
        return obj.rounding_mode == 'round' and obj.rounding_step == 1

    def validate_abbreviation(self, value: str) -> str:
        value = value.strip().upper()
        if not ABBREVIATION_PATTERN.match(value):
            raise serializers.ValidationError('Use capital letters, digits and _ only, starting with a letter (e.g. BASIC, HRA, PF_EE).')
        if value.lower() in BASE_CONTEXT_NAMES:
            raise serializers.ValidationError(f'{value} is a reserved name.')
        if self.instance is not None and value != self.instance.code:
            from apps.payroll.services_salary_masters import usage_problem
            problem = usage_problem(self.instance.code, 'renamed')
            if problem:
                raise serializers.ValidationError(problem)
        if PayComponent.objects.filter(code=value).exclude(pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError('Another component already uses this abbreviation.')
        return value

    def validate_type(self, value: str) -> str:
        if value not in dict(PayComponent.CATEGORY_CHOICES):
            raise serializers.ValidationError('Choose Earning or Deduction.')
        return value

    def validate_formula(self, value):
        return _checked_expression(value, 'Formula')

    def validate_condition(self, value):
        return _checked_expression(value, 'Condition')

    def validate(self, attrs):
        if self.instance is not None and self.instance.is_active and attrs.get('is_active') is False:
            from apps.payroll.services_salary_masters import usage_problem
            problem = usage_problem(self.instance.code, 'switched off', include_drafts=False)
            if problem:
                raise serializers.ValidationError({'is_active': problem})
        method = attrs.get('calculation_method', getattr(self.instance, 'calculation_method', ''))
        formula = attrs.get('formula', getattr(self.instance, 'formula', ''))
        if method == PayComponent.METHOD_FORMULA and not formula and not attrs.get('variable_based_on_taxable_salary'):
            raise serializers.ValidationError({'formula': 'Enter the formula.'})
        return attrs


class StructureRowSerializer(serializers.ModelSerializer):
    abbreviation = serializers.CharField(source='component_code', max_length=40)
    amount = PlainDecimalField(source='value', max_digits=12, decimal_places=4, required=False, allow_null=True)
    sequence = serializers.IntegerField(source='order', required=False, min_value=0)

    class Meta:
        model = PayStructureComponent
        fields = ('id', 'abbreviation', 'formula', 'condition', 'amount', 'sequence', 'min_amount', 'max_amount')
        read_only_fields = ('id',)

    def validate_formula(self, value):
        return _checked_expression(value, 'Formula')

    def validate_condition(self, value):
        return _checked_expression(value, 'Condition')


class StructureSerializer(serializers.ModelSerializer):
    rows = StructureRowSerializer(source='structure_components', many=True, read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    copied_from_code = serializers.CharField(source='copied_from.code', read_only=True, default=None)

    class Meta:
        model = PayStructure
        fields = (
            'id', 'code', 'name', 'description', 'payroll_frequency', 'currency', 'version', 'status', 'status_label',
            'copied_from', 'copied_from_code', 'submitted_at', 'cancelled_at', 'is_active', 'rows', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'version', 'status', 'copied_from', 'submitted_at', 'cancelled_at', 'created_at', 'updated_at')

    def validate_code(self, value: str) -> str:
        value = value.strip().upper()
        if not ABBREVIATION_PATTERN.match(value.replace('-', '_')):
            raise serializers.ValidationError('Use capital letters, digits, - and _ only.')
        return value


class AssignmentSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    structure_code = serializers.CharField(source='pay_structure.code', read_only=True, default=None)
    from_date = serializers.DateField(source='effective_from')
    status_label = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = EmployeeCompensation
        fields = (
            'id', 'employee', 'employee_code', 'employee_name', 'pay_structure', 'structure_code', 'from_date', 'annual_ctc',
            'base', 'variable', 'income_tax_slab', 'payroll_payable_account', 'status', 'status_label',
            'submitted_at', 'cancelled_at', 'created_at',
        )
        read_only_fields = ('id', 'status', 'submitted_at', 'cancelled_at', 'created_at')
        extra_kwargs = {'annual_ctc': {'required': False}}

    def validate(self, attrs):
        for field in ('base', 'variable', 'annual_ctc'):
            if attrs.get(field) is not None and attrs[field] < 0:
                raise serializers.ValidationError({field: 'Cannot be negative.'})
        return attrs


class PayrollPeriodSerializer(serializers.ModelSerializer):
    sub_periods = serializers.SerializerMethodField()

    class Meta:
        model = PayrollPeriod
        fields = ('id', 'name', 'start_date', 'end_date', 'frequency', 'is_active', 'sub_periods', 'created_at')
        read_only_fields = ('id', 'created_at')

    def get_sub_periods(self, obj) -> list:
        return [{'start': start, 'end': end} for start, end in sub_periods(obj.start_date, obj.end_date, obj.frequency)]

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end <= start:
            raise serializers.ValidationError({'end_date': 'The end date must be after the start date.'})
        if start and end and (end - start).days > 366:
            raise serializers.ValidationError({'end_date': 'A payroll period can be at most one year.'})
        return attrs


class SlabRowSerializer(serializers.Serializer):
    from_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0'))
    to_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    percent = serializers.DecimalField(max_digits=6, decimal_places=3, min_value=Decimal('0'), max_value=Decimal('100'))
    condition = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_condition(self, value):
        return _checked_expression(value, 'Condition')


class ChargeSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    percent_of_tax = PlainDecimalField(max_digits=6, decimal_places=3, min_value=Decimal('0'), max_value=Decimal('100'))
