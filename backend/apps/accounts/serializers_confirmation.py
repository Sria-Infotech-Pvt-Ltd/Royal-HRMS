"""What the Confirmation dialog may send, and what is sent back. Fields outside these lists are ignored."""
from decimal import Decimal

from rest_framework import serializers

from apps.accounts.models import EmployeeConfirmation
from apps.accounts.services_confirmation_delivery import is_interrupted
from apps.payroll.models import SalaryStructure


PAY_PROBLEM = 'Something has to be corrected first. Somebody who may see salaries can open the details.'


class ConfirmationInputSerializer(serializers.Serializer):
    effective_date = serializers.DateField(error_messages={'required': 'Choose the effective date.', 'invalid': 'effective_date must be in YYYY-MM-DD format.'})
    annual_ctc = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal('1'),
        error_messages={'required': 'Enter the annual CTC.', 'null': 'Enter the annual CTC.', 'invalid': 'The annual CTC must be a number.',
                        'min_value': 'The annual CTC must be greater than zero.', 'max_digits': 'The annual CTC is too large.',
                        'max_whole_digits': 'The annual CTC is too large.'})
    salary_structure = serializers.PrimaryKeyRelatedField(
        queryset=SalaryStructure.objects.filter(is_active=True), required=False, allow_null=True,
        error_messages={'does_not_exist': 'That salary structure is not available.', 'incorrect_type': 'That salary structure is not available.'})
    designation = serializers.CharField(max_length=150, required=False, allow_blank=True)
    # Only used for an intern whose record holds no internship dates (services_confirmation_plan.lacks_internship_dates).
    internship_start = serializers.DateField(required=False, allow_null=True, error_messages={'invalid': 'internship_start must be in YYYY-MM-DD format.'})
    internship_end = serializers.DateField(required=False, allow_null=True, error_messages={'invalid': 'internship_end must be in YYYY-MM-DD format.'})

    def validate(self, attrs: dict) -> dict:
        start, end = attrs.pop('internship_start', None), attrs.pop('internship_end', None)
        if bool(start) != bool(end):
            raise serializers.ValidationError({'internship_end' if start else 'internship_start': 'Enter both internship dates, or leave both empty.'})
        attrs['internship_dates'] = (start, end) if start else None
        return attrs


class ConfirmationApplySerializer(ConfirmationInputSerializer):
    request_key = serializers.UUIDField(error_messages={'required': 'Reload the page and open the dialog again.', 'invalid': 'Reload the page and open the dialog again.'})
    remarks = serializers.CharField(max_length=300, required=False, allow_blank=True)
    # Only matters when the effective date is still to come: True confirms at once, False waits for that date.
    apply_now = serializers.BooleanField(required=False, default=False)


def confirmation_dict(confirmation: EmployeeConfirmation, *, can_see_pay: bool) -> dict:
    data = {
        'id': str(confirmation.pk), 'status': confirmation.status, 'effective_date': confirmation.effective_date.isoformat(),
        'applied_at': confirmation.applied_at, 'designation': confirmation.designation,
        # A payroll message may name an amount, so only people who see pay get its text.
        'apply_error': confirmation.apply_error if can_see_pay or not confirmation.apply_error else PAY_PROBLEM,
        'new_employee_id': confirmation.new_employee_id,
        'has_internship': confirmation.has_internship, 'remarks': confirmation.remarks,
        'email_state': 'interrupted' if is_interrupted(confirmation) else confirmation.email_state, 'email_error': confirmation.email_error,
        'email_attempts': confirmation.email_attempts, 'emailed_at': confirmation.emailed_at,
        'created_by': confirmation.created_by.full_name if confirmation.created_by else '', 'created_at': confirmation.created_at,
    }
    if can_see_pay:
        data['annual_ctc'] = str(confirmation.annual_ctc)
    return data
