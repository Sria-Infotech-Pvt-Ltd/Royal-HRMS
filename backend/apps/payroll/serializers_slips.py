"""Serializers for new-engine salary slips and Additional Salary."""
from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_salary_slip import AdditionalSalary, SalarySlip, SalarySlipLine
from apps.payroll.serializers_masters import PlainDecimalField

MONEY = dict(max_digits=14, decimal_places=2)


class SlipLineSerializer(serializers.ModelSerializer):
    amount = PlainDecimalField(**MONEY)
    default_amount = PlainDecimalField(**MONEY)
    additional_amount = PlainDecimalField(**MONEY)

    class Meta:
        model = SalarySlipLine
        fields = ('component_code', 'label', 'group', 'amount', 'default_amount', 'additional_amount', 'is_statistical')


class SalarySlipSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    structure_code = serializers.CharField(source='structure.code', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    lines = SlipLineSerializer(many=True, read_only=True)
    total_working_days = PlainDecimalField(max_digits=5, decimal_places=2, read_only=True)
    payment_days = PlainDecimalField(max_digits=5, decimal_places=2, read_only=True)
    leave_without_pay = PlainDecimalField(max_digits=5, decimal_places=2, read_only=True)
    absent_days = PlainDecimalField(max_digits=5, decimal_places=2, read_only=True)
    gross_pay = PlainDecimalField(read_only=True, **MONEY)
    total_deduction = PlainDecimalField(read_only=True, **MONEY)
    net_pay = PlainDecimalField(read_only=True, **MONEY)
    rounded_total = PlainDecimalField(read_only=True, **MONEY)
    has_tax_sheet = serializers.SerializerMethodField()

    class Meta:
        model = SalarySlip
        fields = (
            'id', 'employee', 'employee_code', 'employee_name', 'period_start', 'period_end', 'posting_date', 'structure_code',
            'segments', 'currency', 'total_working_days', 'payment_days', 'leave_without_pay', 'absent_days', 'gross_pay',
            'total_deduction', 'net_pay', 'rounded_total', 'net_pay_in_words', 'status', 'status_label', 'is_shadow', 'lines',
            'submitted_at', 'cancelled_at', 'created_at', 'has_tax_sheet',
        )
        read_only_fields = fields

    def get_has_tax_sheet(self, obj) -> bool:
        return bool(obj.tax_sheet)


class SlipRequestSerializer(serializers.Serializer):
    employee = serializers.UUIDField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    posting_date = serializers.DateField(required=False)

    def validate(self, attrs):
        if attrs['period_end'] < attrs['period_start']:
            raise serializers.ValidationError({'period_end': 'The end date is before the start date.'})
        if (attrs['period_end'] - attrs['period_start']).days > 62:
            raise serializers.ValidationError({'period_end': 'A slip covers at most two months.'})
        return attrs


class AdditionalSalarySerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    component = serializers.SlugRelatedField(slug_field='code', queryset=PayComponent.objects.filter(is_active=True))
    component_name = serializers.CharField(source='component.name', read_only=True)
    amount = PlainDecimalField(min_value=Decimal('0'), **MONEY)
    status_label = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = AdditionalSalary
        fields = ('id', 'employee', 'employee_code', 'employee_name', 'component', 'component_name', 'amount', 'payroll_date',
                  'overwrite_existing', 'deduct_full_tax_on_selected_payroll_date', 'reason', 'status', 'status_label', 'created_at')
        read_only_fields = ('id', 'status', 'created_at')
