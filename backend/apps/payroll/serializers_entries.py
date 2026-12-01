"""Payroll Entry API shapes. Errors carry employee code and reason only; money appears only in the summary (payroll.view)."""
from rest_framework import serializers

from apps.payroll.models_payroll_entry import PayrollEntry, PayrollEntryEmployee


class EntryRequestSerializer(serializers.Serializer):
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    posting_date = serializers.DateField(required=False, allow_null=True)
    branch = serializers.CharField(required=False, allow_blank=True, max_length=100)
    department = serializers.CharField(required=False, allow_blank=True, max_length=100)
    designation = serializers.CharField(required=False, allow_blank=True, max_length=100)

    def validate(self, attrs):
        if attrs['period_end'] < attrs['period_start']:
            raise serializers.ValidationError({'period_end': 'The end date is before the start date.'})
        return attrs


class EntryRunSerializer(serializers.Serializer):
    retry_failed = serializers.BooleanField(required=False, default=False)


class EntrySubmitSerializer(serializers.Serializer):
    acknowledge_failed = serializers.BooleanField(required=False, default=False)


class EntryCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class PayrollEntrySerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    prepared_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PayrollEntry
        fields = ['id', 'period_start', 'period_end', 'posting_date', 'filters', 'status', 'status_display', 'is_shadow',
                  'total_employees', 'processed_count', 'created_count', 'failed_count', 'started_at', 'finished_at',
                  'prepared_by_name', 'submitted_at', 'cancelled_at', 'cancel_reason', 'created_at']

    def get_prepared_by_name(self, entry) -> str:
        return entry.prepared_by.full_name if entry.prepared_by_id else ''


class EntryErrorSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)

    class Meta:
        model = PayrollEntryEmployee
        fields = ['id', 'employee_code', 'error', 'attempts']
