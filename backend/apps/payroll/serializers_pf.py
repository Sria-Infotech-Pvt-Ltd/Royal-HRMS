from decimal import Decimal

from rest_framework import serializers

from apps.payroll.models import EmployeePFSettings


class EmployeePFSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeePFSettings
        fields = [
            'id', 'employee', 'pf_membership', 'eps_status', 'contribution_basis', 'higher_wage_ceiling',
            'eps_on_higher_wages', 'vpf_rate', 'reason', 'updated_at',
        ]
        read_only_fields = ['id', 'employee', 'updated_at']

    @staticmethod
    def defaults(employee_pk) -> dict:
        return {
            'id': None, 'employee': str(employee_pk), 'pf_membership': EmployeePFSettings.MEMBER,
            'eps_status': EmployeePFSettings.EPS_ELIGIBLE, 'contribution_basis': '', 'higher_wage_ceiling': None,
            'eps_on_higher_wages': False, 'vpf_rate': None, 'reason': '', 'updated_at': None,
        }

    def validate_vpf_rate(self, value):
        if value is not None and not (Decimal('0') <= value <= Decimal('100')):
            raise serializers.ValidationError('VPF must be between 0% and 100% of the PF contribution base.')
        return value

    def validate(self, data):
        def current(key):
            return data.get(key, getattr(self.instance, key, None) if self.instance else None)

        basis = current('contribution_basis') or ''
        if current('higher_wage_ceiling') is not None and basis != EmployeePFSettings.BASIS_HIGHER_WAGES:
            raise serializers.ValidationError({'higher_wage_ceiling': 'A higher-wage cap needs "Approved higher wages".'})
        if current('eps_on_higher_wages') and basis != EmployeePFSettings.BASIS_HIGHER_WAGES:
            raise serializers.ValidationError({'eps_on_higher_wages': 'Higher pension needs "Approved higher wages".'})
        exceptional = (
            current('pf_membership') == EmployeePFSettings.EXCLUDED
            or current('eps_status') != EmployeePFSettings.EPS_ELIGIBLE
            or basis == EmployeePFSettings.BASIS_HIGHER_WAGES
        )
        if exceptional and not (current('reason') or '').strip():
            raise serializers.ValidationError({'reason': 'Give the reason (and approval reference) for this PF setting.'})
        return data
