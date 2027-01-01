from core.access import can_manage_branch, can_manage_team
from core.permissions import has_perm
from decimal import Decimal
import logging
import re

from rest_framework import serializers

from core.file_validation import validate_file_content as _validate_file_content
from core.person_photos import photo_url_of
from core.permissions import has_perm as _has_perm

from .profile_change_fields import spec_for_key, spec_for_label
from .services_profile_change import ProfileChangeError, clean_new_value, display_current, suggested_spec
from .services_profile_correction import parse_profile_correction, profile_correction_problem
from .models import (
    APPROVAL_PENDING,
    CarryForwardLog,
    Expense, ExpenseReceipt,
    Holiday,
    LeaveBalance, LeavePolicy, LeaveRequest,
    LEAVE_TYPE_CHOICES, DURATION_CHOICES,
    WorkFromHomeRequest,
    WFHSavedLocation,
    SeparationRequest,
    SEPARATION_NOTICE_PERIOD_APPLICABLE_TYPES, SEPARATION_REASON_APPLICABLE_TYPES,
    SEP_PENDING, SEP_STAGE2_PENDING, SEP_APPROVED, SEP_REJECTED, SEP_CANCELLED,
    SEP_STAGE_HR, SEP_STAGE_MANAGER, SEP_STAGE_BRANCH_ADMIN,
    SEP_CLEARANCE_MANAGER,
    SEP_SETTLEMENT_DRAFT, SEP_SETTLEMENT_FINALIZED,
    SeparationApprovalStage, SeparationHandoverTask, SeparationClearance,
    SeparationDocument, SeparationActivity, SeparationSettlement,
    HRHelpRequest,
    HR_HELP_RESOLVED,
    EmployeeDocumentSubmission,
    EMP_DOC_TAX_PROOF,
)

logger = logging.getLogger(__name__)

MAX_RECEIPT_SIZE   = 5 * 1024 * 1024
# A bill may be dated up to this many months before the current financial year starts.
EXPENSE_BACKDATE_MONTHS = 4
ALLOWED_MIME_TYPES = {'image/jpeg', 'image/png', 'application/pdf'}


class ExpenseReceiptSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model  = ExpenseReceipt
        fields = ['id', 'url']

    def get_url(self, obj: ExpenseReceipt) -> str | None:
        if not obj.file:
            return None
        request = self.context.get('request')
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url


class ExpenseSerializer(serializers.ModelSerializer):
    employee_name  = serializers.SerializerMethodField()
    branch_name    = serializers.SerializerMethodField()
    receipts       = ExpenseReceiptSerializer(many=True, read_only=True)
    expense_ref    = serializers.SerializerMethodField()
    employee_code  = serializers.SerializerMethodField()
    employee_email = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model  = Expense
        fields = [
            'expense_number', 'expense_ref', 'title', 'category', 'amount', 'expense_date',
            'description', 'status', 'remarks', 'receipts',
            'employee_name', 'employee_code', 'employee_email', 'profile_photo_url', 'branch_name', 'created_at',
        ]
        # The approver's reason: set only by the approve / reject decision, never by an edit.
        read_only_fields = ['remarks']

    def get_profile_photo_url(self, obj: Expense):
        return photo_url_of(obj.employee, self.context.get('request')) if obj.employee_id else None

    def get_employee_code(self, obj: Expense) -> str:
        return (obj.employee.employee_id or '') if obj.employee_id else ''

    def get_employee_email(self, obj: Expense) -> str:
        # Shown in the approval dialog's email preview: masked, the full address is not needed on screen.
        from core.masking import mask_email
        return mask_email(obj.employee.email) if obj.employee_id else ''

    def get_expense_ref(self, obj: Expense) -> str:
        if obj.expense_number is None:
            return ''
        return f'EXP{obj.expense_number:03d}'

    def get_employee_name(self, obj: Expense) -> str:
        return obj.employee.full_name if obj.employee_id else ''

    def get_branch_name(self, obj: Expense) -> str:
        return obj.branch.branch_name if obj.branch_id else ''


class ExpenseCreateSerializer(serializers.ModelSerializer):
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)

    class Meta:
        model  = Expense
        fields = ['title', 'category', 'amount', 'expense_date', 'description']

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Amount must be greater than zero.')
        return value

    def validate_expense_date(self, value):
        from django.utils import timezone
        from apps.accounts.utils import get_backdated_claim_window, get_company_financial_year_config
        start_month = get_company_financial_year_config()['financial_year_start_month']
        earliest, latest = get_backdated_claim_window(timezone.localdate(), start_month, EXPENSE_BACKDATE_MONTHS)
        if not earliest <= value <= latest:
            raise serializers.ValidationError(
                f'Expense date must be between {earliest:%d/%m/%Y} and {latest:%d/%m/%Y} '
                '(the current financial year plus the last few months of the previous one).'
            )
        return value

    def validate_category(self, value):
        lowered  = value.strip().lower()
        valid    = [c[0] for c in Expense.CATEGORY_CHOICES]
        if lowered in valid:
            return lowered
        by_label = {label.lower(): key for key, label in Expense.CATEGORY_CHOICES}
        if lowered in by_label:
            return by_label[lowered]
        raise serializers.ValidationError(
            f'Invalid category. Choose from: {", ".join(valid)}.'
        )

    def validate(self, attrs):
        if not attrs.get('title'):
            label_map      = {key: label for key, label in Expense.CATEGORY_CHOICES}
            category       = attrs.get('category', '')
            attrs['title'] = label_map.get(category, category.capitalize())
        return attrs


def validate_receipt_file(file) -> None:
    if file.size > MAX_RECEIPT_SIZE:
        raise serializers.ValidationError('Each receipt must be under 5 MB.')
    content_type = getattr(file, 'content_type', '')
    if content_type not in ALLOWED_MIME_TYPES:
        raise serializers.ValidationError('Only PDF, JPG, and PNG receipts are accepted.')
    content_error = _validate_file_content(file, content_type)
    if content_error:
        raise serializers.ValidationError(content_error)


# ─── Leave serializers ────────────────────────────────────────────────────────

_LEAVE_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z -]*$")

_POLICY_RULE_FIELDS = [
    # Application Rules
    'minimum_leave_duration', 'maximum_leave_duration', 'maximum_consecutive_days',
    'minimum_notice_period', 'allow_half_day', 'allow_backdated_leave',
    'maximum_backdated_days', 'allow_future_leave', 'maximum_future_days',
    # Holiday & Week-off Rules
    'sandwich_leave_enabled', 'count_holidays_as_leave', 'count_weekoffs_as_leave',
    # Eligibility Rules
    'applicable_branches', 'applicable_departments', 'applicable_designations',
    'applicable_employment_types', 'applicable_gender', 'minimum_service_period',
    # How the leave is given: every year to everyone, or per case on request (maternity, paternity)
    'grant_mode',
    # Documentation Rules
    'attachment_required', 'medical_certificate_required', 'medical_certificate_after_days',
    # Leave Restrictions
    'allow_negative_balance', 'convert_to_lop', 'allow_leave_cancellation',
    'cancellation_allowed_until',
    # Additional Rules
    'allow_probation_leave', 'allow_notice_period_leave', 'allow_leave_extension',
    'allow_leave_combination',
]


class LeavePolicySerializer(serializers.ModelSerializer):
    leave_type_display = serializers.SerializerMethodField()
    matches_gender_for_requester = serializers.SerializerMethodField()

    class Meta:
        model  = LeavePolicy
        fields = (
            ['id', 'leave_type', 'leave_type_display', 'matches_gender_for_requester', 'annual_days', 'accrual_frequency', 'can_carry_forward',
             'max_carry_forward_days', 'carry_forward_type', 'carry_forward_mode',
             'carry_forward_expiry_days', 'policy_note', 'is_active']
            + _POLICY_RULE_FIELDS
            + ['updated_at']
        )

    def get_leave_type_display(self, obj) -> str:
        if obj.leave_type_label:
            return obj.leave_type_label
        return dict(LEAVE_TYPE_CHOICES).get(obj.leave_type, obj.leave_type.replace('_', ' ').title())

    def get_matches_gender_for_requester(self, obj) -> bool:
        request = self.context.get('request')
        if not request:
            return True
        from .services_leave_ledger import employee_matches_policy_gender

        return employee_matches_policy_gender(request.user, obj)


class LeavePolicyCreateSerializer(serializers.Serializer):
    leave_type_label       = serializers.CharField(max_length=100)
    annual_days            = serializers.DecimalField(max_digits=5, decimal_places=1, default=0)
    can_carry_forward         = serializers.BooleanField(default=False)
    max_carry_forward_days    = serializers.IntegerField(default=0, min_value=0)
    carry_forward_type        = serializers.ChoiceField(choices=['limited', 'unlimited'], default='limited', required=False)
    carry_forward_mode        = serializers.ChoiceField(choices=['automatic', 'manual'], default='automatic', required=False)
    carry_forward_expiry_days = serializers.IntegerField(default=0, min_value=0, required=False)
    accrual_frequency         = serializers.ChoiceField(choices=['annual', 'monthly'], default='annual', required=False)
    policy_note               = serializers.CharField(required=False, default='', allow_blank=True)
    is_active              = serializers.BooleanField(default=True)
    # Application Rules
    minimum_leave_duration   = serializers.DecimalField(max_digits=4, decimal_places=1, default=0.5, required=False)
    maximum_leave_duration   = serializers.IntegerField(min_value=0, default=0, required=False)
    maximum_consecutive_days = serializers.IntegerField(min_value=0, default=0, required=False)
    minimum_notice_period    = serializers.IntegerField(min_value=0, default=0, required=False)
    allow_half_day           = serializers.BooleanField(default=True, required=False)
    allow_backdated_leave    = serializers.BooleanField(default=False, required=False)
    maximum_backdated_days   = serializers.IntegerField(min_value=0, default=0, required=False)
    allow_future_leave       = serializers.BooleanField(default=True, required=False)
    maximum_future_days      = serializers.IntegerField(min_value=0, default=0, required=False)
    # Holiday & Week-off Rules
    sandwich_leave_enabled  = serializers.BooleanField(default=False, required=False)
    count_holidays_as_leave = serializers.BooleanField(default=False, required=False)
    count_weekoffs_as_leave = serializers.BooleanField(default=False, required=False)
    # Eligibility Rules
    applicable_branches         = serializers.ListField(child=serializers.CharField(allow_blank=True), default=list, required=False)
    applicable_departments      = serializers.ListField(child=serializers.CharField(allow_blank=True), default=list, required=False)
    applicable_designations     = serializers.ListField(child=serializers.CharField(allow_blank=True), default=list, required=False)
    applicable_employment_types = serializers.ListField(child=serializers.CharField(allow_blank=True), default=list, required=False)
    applicable_gender           = serializers.ChoiceField(choices=['all', 'male', 'female'], default='all', required=False)
    minimum_service_period      = serializers.IntegerField(min_value=0, default=0, required=False)
    grant_mode                  = serializers.ChoiceField(choices=['annual', 'on_request'], default='annual', required=False)
    # Documentation Rules
    attachment_required            = serializers.BooleanField(default=False, required=False)
    medical_certificate_required   = serializers.BooleanField(default=False, required=False)
    medical_certificate_after_days = serializers.IntegerField(min_value=0, default=3, required=False)
    # Leave Restrictions
    allow_negative_balance     = serializers.BooleanField(default=False, required=False)
    convert_to_lop             = serializers.BooleanField(default=False, required=False)
    allow_leave_cancellation   = serializers.BooleanField(default=True, required=False)
    cancellation_allowed_until = serializers.IntegerField(min_value=0, default=0, required=False)
    # Additional Rules
    allow_probation_leave     = serializers.BooleanField(default=False, required=False)
    allow_notice_period_leave = serializers.BooleanField(default=False, required=False)
    allow_leave_extension     = serializers.BooleanField(default=False, required=False)
    allow_leave_combination   = serializers.BooleanField(default=False, required=False)

    def validate_leave_type_label(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Display name cannot be empty.')
        if not _LEAVE_NAME_RE.match(value):
            raise serializers.ValidationError(
                'Display name can only contain letters, spaces, and hyphens — no numbers or special characters.'
            )
        key = value.lower().replace(' ', '_').replace('-', '_')
        if LeavePolicy.objects.filter(leave_type=key).exists():
            raise serializers.ValidationError('A leave type with this name already exists.')
        return value

    def validate_annual_days(self, value):
        if value < 0:
            raise serializers.ValidationError('Annual days cannot be negative.')
        return value

    def validate_applicable_employment_types(self, value):
        # One master list for employment types: what is typed ("Full-time") is stored as the canonical value ("Permanent"),
        # because eligibility compares it with the employee's own employment type.
        from apps.accounts.employment_types import invalid_employment_type_message, normalize_employment_type
        canonical = []
        for raw in value:
            if not (raw or '').strip():
                continue
            matched = normalize_employment_type(raw)
            if matched is None:
                raise serializers.ValidationError(invalid_employment_type_message())
            if matched not in canonical:
                canonical.append(matched)
        return canonical

    def validate(self, data):
        max_dur = data.get('maximum_leave_duration', 0)
        min_dur = float(data.get('minimum_leave_duration', 0.5))
        if max_dur and min_dur and max_dur < min_dur:
            raise serializers.ValidationError({'maximum_leave_duration': 'Maximum duration must be ≥ minimum duration.'})
        if data.get('medical_certificate_required') and not data.get('medical_certificate_after_days'):
            raise serializers.ValidationError({'medical_certificate_after_days': 'Required when medical certificate is enabled.'})

        can_carry_forward      = data.get('can_carry_forward', False)
        max_carry_forward_days = data.get('max_carry_forward_days', 0)
        if not can_carry_forward:
            # Carry forward is off — any stale days left in the field are ignored,
            # not just disabled in the UI. Prevents a disabled-but-nonzero value
            # from silently persisting to the database.
            data['max_carry_forward_days'] = 0
        elif max_carry_forward_days < 1:
            raise serializers.ValidationError(
                {'max_carry_forward_days': 'Must be at least 1 when carry forward is enabled.'}
            )
        return data


class LeavePolicyUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = LeavePolicy
        fields = (
            ['annual_days', 'accrual_frequency', 'can_carry_forward', 'max_carry_forward_days',
             'carry_forward_type', 'carry_forward_mode', 'carry_forward_expiry_days',
             'policy_note', 'is_active']
            + _POLICY_RULE_FIELDS
        )

    def validate_applicable_employment_types(self, value):
        # Same rule as the full policy serializer: store the master-list value ("Permanent"), whatever was typed ("Full-time").
        from apps.accounts.employment_types import invalid_employment_type_message, normalize_employment_type
        canonical = []
        for raw in value:
            if not (raw or '').strip():
                continue
            matched = normalize_employment_type(raw)
            if matched is None:
                raise serializers.ValidationError(invalid_employment_type_message())
            if matched not in canonical:
                canonical.append(matched)
        return canonical

    def validate_annual_days(self, value):
        if value < 0:
            raise serializers.ValidationError('Annual days cannot be negative.')
        return value

    def validate(self, data):
        max_dur = data.get('maximum_leave_duration')
        min_dur = data.get('minimum_leave_duration')
        if max_dur is not None and min_dur is not None and max_dur > 0 and float(max_dur) < float(min_dur):
            raise serializers.ValidationError({'maximum_leave_duration': 'Maximum duration must be ≥ minimum duration.'})
        if data.get('medical_certificate_required') and not data.get('medical_certificate_after_days'):
            raise serializers.ValidationError({'medical_certificate_after_days': 'Required when medical certificate is enabled.'})

        can_carry_forward = data.get(
            'can_carry_forward',
            self.instance.can_carry_forward if self.instance else False,
        )
        max_carry_forward_days = data.get(
            'max_carry_forward_days',
            self.instance.max_carry_forward_days if self.instance else 0,
        )
        if not can_carry_forward:
            # Carry forward is off — any stale days left in the field are ignored,
            # not just disabled in the UI. Prevents a disabled-but-nonzero value
            # from silently persisting to the database.
            data['max_carry_forward_days'] = 0
        elif max_carry_forward_days < 1:
            raise serializers.ValidationError(
                {'max_carry_forward_days': 'Must be at least 1 when carry forward is enabled.'}
            )
        return data


class LeaveBalanceSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    available_days = serializers.SerializerMethodField()
    pending_days = serializers.SerializerMethodField()
    leave_type_display = serializers.CharField(source='get_leave_type_display', read_only=True)
    annual_entitlement = serializers.SerializerMethodField()

    class Meta:
        model  = LeaveBalance
        fields = [
            'id', 'employee_name', 'leave_type', 'leave_type_display',
            'year', 'total_days', 'used_days', 'carried_forward',
            'carry_forward_expiry_date', 'available_days', 'pending_days', 'annual_entitlement',
        ]

    def get_employee_name(self, obj):
        return obj.employee.full_name if obj.employee_id else ''

    def get_pending_days(self, obj):
        from .services_leave_ledger import pending_leave_days
        return pending_leave_days(obj.employee, obj.leave_type, obj.year)

    def get_available_days(self, obj):
        # entitlement - used - pending: days asked for but not yet decided are already spoken for
        return float(obj.total_days - obj.used_days) - self.get_pending_days(obj)

    def get_annual_entitlement(self, obj):
        """The policy's full-year entitlement for this leave type (0 for event-based types such as LOP)."""
        policy = LeavePolicy.objects.filter(leave_type=obj.leave_type, is_active=True).only('annual_days').first()
        return float(policy.annual_days) if policy else 0.0


class LeaveRequestSerializer(serializers.ModelSerializer):
    employee_name      = serializers.SerializerMethodField()
    employee_code      = serializers.SerializerMethodField()
    employee_dept      = serializers.SerializerMethodField()
    employee_branch    = serializers.SerializerMethodField()
    leave_type_display = serializers.CharField(source='get_leave_type_display', read_only=True)
    duration_display   = serializers.CharField(source='get_duration_display', read_only=True)
    l1_approver_name   = serializers.SerializerMethodField()
    l1_skipped         = serializers.SerializerMethodField()
    employee_email     = serializers.SerializerMethodField()
    l2_approver_name   = serializers.SerializerMethodField()
    document_url       = serializers.SerializerMethodField()
    can_approve        = serializers.SerializerMethodField()
    can_cancel         = serializers.SerializerMethodField()
    approved_by        = serializers.SerializerMethodField()
    approved_at        = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model  = LeaveRequest
        fields = [
            'id', 'leave_type', 'leave_type_display', 'duration', 'duration_display',
            'start_date', 'end_date', 'total_days', 'lop_days', 'reason', 'status', 'is_lwp',
            'employee_name', 'employee_code', 'employee_dept', 'employee_branch', 'profile_photo_url',
            'employee_email', 'l1_approver_name', 'l1_skipped', 'l1_status', 'l1_remarks', 'l1_actioned_at',
            'l2_approver_name', 'l2_status', 'l2_remarks', 'l2_actioned_at',
            'contact_during_leave', 'handover_to', 'handover_notes',
            'document_url', 'created_at',
            'can_approve', 'can_cancel',
            'approved_by', 'approved_at',
        ]

    def get_profile_photo_url(self, obj):
        return photo_url_of(obj.employee, self.context.get('request')) if obj.employee_id else None

    def get_employee_name(self, obj):
        return obj.employee.full_name if obj.employee_id else ''

    def get_employee_code(self, obj):
        return obj.employee.employee_id if obj.employee_id else ''

    def get_employee_dept(self, obj):
        return obj.employee.department if obj.employee_id else ''

    def get_employee_branch(self, obj):
        return obj.employee.branch if obj.employee_id else ''

    def get_l1_approver_name(self, obj):
        return obj.l1_approver.full_name if obj.l1_approver_id else ''

    def get_employee_email(self, obj):
        from core.masking import mask_email
        return mask_email(obj.employee.email) if obj.employee_id else ''

    def get_l1_skipped(self, obj):
        # No manager stage at all for this request (no manager, or the employee is a manager): it was skipped on purpose.
        return obj.l1_approver_id is None

    def get_l2_approver_name(self, obj):
        return obj.l2_approver.full_name if obj.l2_approver_id else ''

    def get_document_url(self, obj):
        if not obj.document:
            return None
        request = self.context.get('request')
        url = obj.document.url
        return request.build_absolute_uri(url) if request else url

    def get_approved_by(self, obj):
        """Latest actioner: HR if they acted, else manager if they acted, else assigned manager."""
        if obj.l2_status:
            return obj.l2_approver.full_name if obj.l2_approver_id else ''
        if obj.l1_status:
            return obj.l1_approver.full_name if obj.l1_approver_id else ''
        return obj.l1_approver.full_name if obj.l1_approver_id else ''

    def get_approved_at(self, obj):
        """Timestamp of the latest action taken."""
        if obj.l2_actioned_at:
            return obj.l2_actioned_at
        return obj.l1_actioned_at

    def get_can_approve(self, obj):
        """True only for approvers viewing someone else's pending request."""
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        user = request.user
        is_own = obj.employee_id == user.id
        is_pending = obj.status in ('pending', 'l2_pending')
        return has_perm(user, 'leave.approve') and not is_own and is_pending

    def get_can_cancel(self, obj):
        """True only for the employee who submitted the request, while still pending."""
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        is_own    = obj.employee_id == request.user.id
        is_pending = obj.status in ('pending', 'l2_pending')
        return is_own and is_pending


MAX_DOCUMENT_SIZE  = 5 * 1024 * 1024
ALLOWED_DOC_TYPES  = {'image/jpeg', 'image/png', 'application/pdf'}


# ─── Work From Home serializers ───────────────────────────────────────────────

class WorkFromHomeRequestSerializer(serializers.ModelSerializer):
    employee_name    = serializers.SerializerMethodField()
    employee_code    = serializers.SerializerMethodField()
    employee_dept    = serializers.SerializerMethodField()
    employee_branch  = serializers.SerializerMethodField()
    l1_approver_name = serializers.SerializerMethodField()
    l1_skipped = serializers.SerializerMethodField()
    employee_email = serializers.SerializerMethodField()
    l2_approver_name = serializers.SerializerMethodField()
    can_approve      = serializers.SerializerMethodField()
    can_cancel       = serializers.SerializerMethodField()
    can_set_location_policy = serializers.SerializerMethodField()
    location_unlocked_by_name = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model  = WorkFromHomeRequest
        fields = [
            'id', 'start_date', 'end_date', 'reason', 'location_label',
            'latitude', 'longitude', 'location_source', 'status',
            'enforce_location', 'location_unlocked_by_name', 'location_unlocked_at', 'can_set_location_policy',
            'employee_name', 'employee_code', 'employee_dept', 'employee_branch', 'profile_photo_url',
            'employee_email', 'l1_approver_name', 'l1_skipped', 'l1_status', 'l1_remarks', 'l1_actioned_at',
            'l2_approver_name', 'l2_status', 'l2_remarks', 'l2_actioned_at',
            'created_at',
            'can_approve', 'can_cancel',
        ]

    def get_location_unlocked_by_name(self, obj):
        return obj.location_unlocked_by.full_name if obj.location_unlocked_by_id else ''

    def get_can_set_location_policy(self, obj):
        """Whether the viewer may allow / stop "punch from any location" on this request (same people who can approve it)."""
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is None or not getattr(user, 'is_authenticated', False):
            return False
        from apps.hrms.views.wfh_location_policy import can_set_location_policy
        return can_set_location_policy(user, obj)

    def get_profile_photo_url(self, obj):
        return photo_url_of(obj.employee, self.context.get('request')) if obj.employee_id else None

    def get_employee_name(self, obj):
        return obj.employee.full_name if obj.employee_id else ''

    def get_employee_code(self, obj):
        return obj.employee.employee_id if obj.employee_id else ''

    def get_employee_dept(self, obj):
        return obj.employee.department if obj.employee_id else ''

    def get_employee_branch(self, obj):
        return obj.employee.branch if obj.employee_id else ''

    def get_l1_approver_name(self, obj):
        return obj.l1_approver.full_name if obj.l1_approver_id else ''

    def get_employee_email(self, obj):
        from core.masking import mask_email
        return mask_email(obj.employee.email) if obj.employee_id else ''

    def get_l1_skipped(self, obj):
        # No manager stage at all for this request (no manager, or the employee is a manager): it was skipped on purpose.
        return obj.l1_approver_id is None

    def get_l2_approver_name(self, obj):
        return obj.l2_approver.full_name if obj.l2_approver_id else ''

    def get_can_approve(self, obj):
        """True only for approvers viewing someone else's pending request."""
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        user = request.user
        is_own = obj.employee_id == user.id
        is_pending = obj.status in ('pending', 'l2_pending')
        return has_perm(user, 'wfh.approve') and not is_own and is_pending

    def get_can_cancel(self, obj):
        """True only for the employee who submitted the request, while still pending."""
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        is_own = obj.employee_id == request.user.id
        is_pending = obj.status in ('pending', 'l2_pending')
        return is_own and is_pending


class WorkFromHomeRequestCreateSerializer(serializers.ModelSerializer):
    # Optional: the employee's saved location this request was made from. When given, its location_source is copied onto the
    # request (the saved record is the authority on how that point was obtained), whatever the client sent.
    saved_location_id = serializers.UUIDField(required=False, write_only=True)
    # The approver reads this to decide, so it is required (the stored column stays blank-able for requests made before this rule).
    reason = serializers.CharField(
        required=True, allow_blank=False, trim_whitespace=True,
        error_messages={'required': 'Reason is required.', 'blank': 'Reason is required.', 'null': 'Reason is required.'},
    )

    class Meta:
        model  = WorkFromHomeRequest
        fields = ['start_date', 'end_date', 'reason', 'location_label', 'latitude', 'longitude', 'location_source', 'saved_location_id']

    def to_internal_value(self, data):
        # The browser's Geolocation API returns far more decimal precision
        # than the model's decimal_places=6 (e.g. 17.3850445674382) — DRF's
        # DecimalField validates the raw digit count before any rounding, so
        # an unrounded reading fails max_digits even though the value itself
        # is a perfectly valid coordinate. Round here so any client's raw
        # GPS precision is accepted; 6 decimal places is already ~0.11m
        # resolution, far tighter than a WFH geofence check needs.
        data = data.copy()
        for field in ('latitude', 'longitude'):
            if data.get(field) is not None:
                try:
                    data[field] = round(float(data[field]), 6)
                except (TypeError, ValueError):
                    pass  # let the field's own validation report the bad value
        return super().to_internal_value(data)

    def validate(self, data):
        start = data.get('start_date')
        end   = data.get('end_date')
        if start and end and end < start:
            raise serializers.ValidationError({'end_date': 'End date must be on or after start date.'})
        if start:
            from django.utils import timezone
            from apps.hrms.services_wfh_dates import wfh_backdate_limit_days, wfh_start_refusal
            refusal = wfh_start_refusal(start, timezone.localdate(), wfh_backdate_limit_days())
            if refusal:
                raise serializers.ValidationError({'start_date': refusal})
        return data


class WFHSavedLocationSerializer(serializers.ModelSerializer):
    class Meta:
        model  = WFHSavedLocation
        fields = ['id', 'label', 'latitude', 'longitude', 'location_source', 'created_at']
        read_only_fields = ['id', 'created_at']

    def to_internal_value(self, data):
        # Same raw-GPS-precision issue as WorkFromHomeRequestCreateSerializer
        # above — round before DRF's own DecimalField validation runs.
        data = data.copy()
        for field in ('latitude', 'longitude'):
            if data.get(field) is not None:
                try:
                    data[field] = round(float(data[field]), 6)
                except (TypeError, ValueError):
                    pass
        return super().to_internal_value(data)

    def validate_label(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Label is required.')
        return value


class LeaveRequestCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = LeaveRequest
        fields = [
            'leave_type', 'duration', 'start_date', 'end_date',
            'reason', 'contact_during_leave', 'handover_to', 'handover_notes', 'document',
        ]

    def validate_leave_type(self, value):
        if not LeavePolicy.objects.filter(leave_type=value, is_active=True).exists():
            raise serializers.ValidationError('This leave type is not currently active.')
        return value

    def validate_duration(self, value):
        valid = [k for k, _ in DURATION_CHOICES]
        if value not in valid:
            raise serializers.ValidationError('Invalid duration.')
        return value

    def validate_reason(self, value):
        value = value.strip()
        if len(value) < 10:
            raise serializers.ValidationError('Reason must be at least 10 characters.')
        return value

    def validate_document(self, value):
        if value is None:
            return value
        if value.size > MAX_DOCUMENT_SIZE:
            raise serializers.ValidationError('Document must be under 5 MB.')
        content_type = getattr(value, 'content_type', '')
        if content_type not in ALLOWED_DOC_TYPES:
            raise serializers.ValidationError('Only PDF, JPG, and PNG documents are accepted.')
        content_error = _validate_file_content(value, content_type)
        if content_error:
            raise serializers.ValidationError(content_error)
        return value

    def validate(self, data):
        start = data.get('start_date')
        end   = data.get('end_date')
        if start and end and end < start:
            raise serializers.ValidationError({'end_date': 'End date must be on or after start date.'})
        return data


# ─── Holiday serializers ──────────────────────────────────────────────────────

# Letters, spaces, and the punctuation real holiday names use — e.g.
# "New Year's Day", "Dr. B.R. Ambedkar Jayanti" — but never a bare number
# or symbol string (the lookahead requires at least one letter).
_HOLIDAY_NAME_RE = re.compile(r"^(?=.*[A-Za-z])[A-Za-z .'-]+$")

class HolidaySerializer(serializers.ModelSerializer):
    branch_name          = serializers.SerializerMethodField()
    holiday_type_display = serializers.CharField(source='get_holiday_type_display', read_only=True)
    day                  = serializers.SerializerMethodField()
    mandatory_optional   = serializers.SerializerMethodField()

    class Meta:
        model  = Holiday
        fields = [
            'id', 'name', 'date', 'day', 'holiday_type', 'holiday_type_display',
            'is_optional', 'mandatory_optional',
            'description', 'branch', 'branch_name', 'is_active', 'created_at',
        ]

    def get_branch_name(self, obj) -> str:
        return obj.branch.branch_name if obj.branch_id else 'All Branches'

    def get_day(self, obj) -> str:
        return obj.date.strftime('%a')  # "Mon", "Tue", ...

    def get_mandatory_optional(self, obj) -> str:
        return 'Optional' if obj.is_optional else 'Mandatory'


class HolidayCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Holiday
        fields = ['name', 'date', 'holiday_type', 'is_optional', 'description', 'branch', 'is_active']

    def validate_date(self, value):
        if value.year < 2000:
            raise serializers.ValidationError('Date must be year 2000 or later.')
        return value

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Holiday name cannot be empty.')
        if not _HOLIDAY_NAME_RE.match(value):
            raise serializers.ValidationError(
                'Holiday name can only contain letters, spaces, apostrophes, periods, and hyphens — '
                'not just numbers or symbols.'
            )
        return value

    def validate(self, data):
        name   = (data.get('name') or (self.instance.name if self.instance else '')).strip()
        hdate  = data.get('date', self.instance.date if self.instance else None)
        branch = data.get('branch', self.instance.branch if self.instance else None)

        if self.instance:
            # Editing without touching name/date/branch must never fail this check —
            # otherwise pre-existing duplicate rows would block unrelated edits
            # (e.g. toggling is_active) to any of their own siblings forever.
            unchanged = (
                name.lower() == (self.instance.name or '').strip().lower()
                and hdate == self.instance.date
                and branch == self.instance.branch
            )
            if unchanged:
                return data

        if name and hdate:
            qs = Holiday.objects.filter(name__iexact=name, date__year=hdate.year, branch=branch)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'name': f'A holiday named "{name}" already exists for {hdate.year}.'}
                )

        if hdate:
            date_qs = Holiday.objects.filter(date=hdate, branch=branch)
            if self.instance:
                date_qs = date_qs.exclude(pk=self.instance.pk)
            if date_qs.exists():
                branch_label = branch.branch_name if branch else 'All Branches'
                raise serializers.ValidationError(
                    {'date': f'A holiday already exists on {hdate} for {branch_label}.'}
                )
        return data


# ─── Carry Forward serializers ────────────────────────────────────────────────

class CarryForwardInputSerializer(serializers.Serializer):
    from_year = serializers.IntegerField(min_value=2000, max_value=2100)
    to_year   = serializers.IntegerField(min_value=2000, max_value=2100)

    def validate(self, data):
        if data['to_year'] <= data['from_year']:
            raise serializers.ValidationError({'to_year': 'to_year must be greater than from_year.'})
        return data


class CarryForwardLogSerializer(serializers.ModelSerializer):
    executed_by_name = serializers.SerializerMethodField()

    class Meta:
        model  = CarryForwardLog
        fields = [
            'id', 'from_year', 'to_year', 'leave_type', 'executed_by_name',
            'process_mode', 'total_processed', 'total_skipped', 'total_failed',
            'is_completed', 'notes', 'created_at',
        ]

    def get_executed_by_name(self, obj):
        return obj.executed_by.full_name if obj.executed_by_id else 'System'


# ─── Separation — shared permission helper ────────────────────────────────────
# Read-only mirror of the enforcement gate in views/separation_workflow.py —
# drives the can_action/can_approve display flags. The view remains the
# authoritative check; this only has to be a faithful approximation, same as
# LeaveRequestSerializer.get_can_approve vs. leave.py's _can_approve_at_stage.

def _blocked_as_requester(user, sep_request) -> bool:
    """Mirror of segregation_problem in views/separation_workflow.py: whoever raised the request does not also approve, clear or
    finalise it, unless settings.SEPARATION_ALLOW_REQUESTER_APPROVAL switches the rule off. Without this the requester was shown
    Approve/Reject buttons that the server then refused with "You submitted this separation request…"."""
    from django.conf import settings
    return sep_request.created_by_id == user.id and not getattr(settings, 'SEPARATION_ALLOW_REQUESTER_APPROVAL', False)


def _stage_actionable(user, sep_request, stage) -> bool:
    if not user or sep_request.employee_id == user.id or stage.status != APPROVAL_PENDING:
        return False
    # Also guards the list's quick Reject (views/separation.py), which relies on this check: the requester rule holds there too.
    if _blocked_as_requester(user, sep_request):
        return False
    earlier_pending = SeparationApprovalStage.objects.filter(
        request_id=sep_request.id, sequence__lt=stage.sequence, status=APPROVAL_PENDING,
    ).exists()
    if earlier_pending:
        return False
    if has_perm(user, 'settings.edit'):
        return True
    if stage.stage == SEP_STAGE_MANAGER:
        if stage.approver_id:
            return stage.approver_id == user.id
        return has_perm(user, 'separation.approve') and (not user.branch or user.branch == sep_request.employee.branch)
    if stage.stage == SEP_STAGE_BRANCH_ADMIN:
        return bool(
            can_manage_branch(user)
            and (user.branch or '') == (sep_request.employee.branch or '')
        )
    if stage.stage == SEP_STAGE_HR:
        if stage.approver_id:
            return stage.approver_id == user.id
        return has_perm(user, 'separation.approve') and (not user.branch or user.branch == sep_request.employee.branch)
    return False


def _actor_group(actor) -> str:
    """Coarse label for the activity timeline, derived from what the actor can do (not from a role)."""
    from core.access import is_full_access
    if is_full_access(actor):
        return 'system_admin'
    if can_manage_branch(actor):
        return 'branch_admin'
    if can_manage_team(actor):
        return 'manager'
    if has_perm(actor, 'separation.approve'):
        return 'hr_admin'
    return 'employee'


def _authed_user(context):
    request = context.get('request')
    if not request or not request.user or not request.user.is_authenticated:
        return None
    return request.user


# ─── Separation — Approval Stage serializer ───────────────────────────────────

class SeparationApprovalStageSerializer(serializers.ModelSerializer):
    stage_display  = serializers.CharField(source='get_stage_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    approver_name  = serializers.SerializerMethodField()
    can_action     = serializers.SerializerMethodField()

    class Meta:
        model  = SeparationApprovalStage
        fields = [
            'id', 'stage', 'stage_display', 'sequence', 'status', 'status_display',
            'approver_name', 'remarks', 'actioned_at', 'can_action',
        ]

    def get_approver_name(self, obj):
        return obj.approver.full_name if obj.approver_id else ''

    def get_can_action(self, obj):
        user = _authed_user(self.context)
        return bool(user) and _stage_actionable(user, obj.request, obj)


# ─── Separation Request serializers ───────────────────────────────────────────

class SeparationRequestSerializer(serializers.ModelSerializer):
    request_ref             = serializers.SerializerMethodField()
    is_stale                = serializers.SerializerMethodField()
    employee_name           = serializers.SerializerMethodField()
    employee_code           = serializers.SerializerMethodField()
    employee_department     = serializers.SerializerMethodField()
    employee_designation    = serializers.SerializerMethodField()
    reporting_manager       = serializers.SerializerMethodField()
    created_by_name          = serializers.SerializerMethodField()
    separation_type_display = serializers.CharField(source='get_separation_type_display', read_only=True)
    reason_display           = serializers.CharField(source='get_reason_display', read_only=True)
    status_display           = serializers.SerializerMethodField()
    document_url             = serializers.SerializerMethodField()
    approval_stages           = SeparationApprovalStageSerializer(many=True, read_only=True)
    can_approve               = serializers.SerializerMethodField()
    can_cancel                = serializers.SerializerMethodField()
    can_edit                  = serializers.SerializerMethodField()
    can_delete                = serializers.SerializerMethodField()
    is_own                    = serializers.SerializerMethodField()
    # The signed-in person raised this request, so another approver has to take each step (the page says so instead of buttons).
    is_requester_blocked      = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model  = SeparationRequest
        fields = [
            'id', 'request_ref', 'is_stale', 'separation_type', 'separation_type_display', 'reason', 'reason_display', 'reason_note',
            'request_date', 'proposed_last_working_day', 'notice_period_days', 'comments',
            'status', 'status_display',
            'employee_name', 'employee_code', 'employee_department', 'employee_designation', 'reporting_manager', 'profile_photo_url',
            'document_url', 'created_by_name', 'approval_stages',
            'can_approve', 'can_cancel', 'can_edit', 'can_delete', 'is_own', 'is_requester_blocked', 'created_at',
        ]

    def get_request_ref(self, obj):
        return f'SEP-{obj.request_number}' if obj.request_number else ''

    def get_is_stale(self, obj):
        """Still waiting for a decision although the last working day has already passed: flagged for HR, never auto-closed."""
        from datetime import date
        from .models import SEP_PENDING, SEP_STAGE2_PENDING
        return obj.status in (SEP_PENDING, SEP_STAGE2_PENDING) and obj.proposed_last_working_day < date.today()

    def get_profile_photo_url(self, obj):
        return photo_url_of(obj.employee, self.context.get('request')) if obj.employee_id else None

    def get_employee_name(self, obj):
        return obj.employee.full_name if obj.employee_id else ''

    def get_employee_code(self, obj):
        return obj.employee.employee_id if obj.employee_id else ''

    def get_employee_department(self, obj):
        return obj.employee.department if obj.employee_id else ''

    def get_employee_designation(self, obj):
        return obj.employee.designation if obj.employee_id else ''

    def get_reporting_manager(self, obj):
        mgr = (obj.employee.reporting_manager or obj.employee.dotted_line_manager) if obj.employee_id else None
        if not mgr:
            return None
        return {'id': mgr.employee_id, 'name': mgr.full_name}

    def get_created_by_name(self, obj):
        return obj.created_by.full_name if obj.created_by_id else ''

    def get_document_url(self, obj):
        if not obj.document:
            return None
        request = self.context.get('request')
        url = obj.document.url
        return request.build_absolute_uri(url) if request else url

    def get_status_display(self, obj):
        if obj.status in (SEP_APPROVED, SEP_REJECTED, SEP_CANCELLED):
            return obj.get_status_display()
        stage = next((s for s in sorted(obj.approval_stages.all(), key=lambda s: s.sequence) if s.status == APPROVAL_PENDING), None)
        if stage:
            return f'{stage.get_stage_display().replace(" Approval", "")} Review'
        return obj.get_status_display()

    def get_can_approve(self, obj):
        user = _authed_user(self.context)
        if not user or obj.status not in (SEP_PENDING, SEP_STAGE2_PENDING):
            return False
        return any(_stage_actionable(user, obj, s) for s in obj.approval_stages.all())

    def get_can_cancel(self, obj):
        user = _authed_user(self.context)
        return bool(user and obj.employee_id == user.id and obj.status in (SEP_PENDING, SEP_STAGE2_PENDING))

    def get_can_edit(self, obj):
        return self.get_can_cancel(obj)

    def get_is_own(self, obj):
        user = _authed_user(self.context)
        return bool(user and obj.employee_id == user.id)

    def get_is_requester_blocked(self, obj):
        user = _authed_user(self.context)
        return bool(user) and _blocked_as_requester(user, obj)

    def get_can_delete(self, obj):
        user = _authed_user(self.context)
        if not user or obj.employee_id == user.id or obj.status not in (SEP_PENDING, SEP_STAGE2_PENDING):
            return False
        return any(_stage_actionable(user, obj, s) for s in obj.approval_stages.all())


MAX_SEPARATION_DOC_SIZE   = 5 * 1024 * 1024
ALLOWED_SEPARATION_DOC_TYPES = {'image/jpeg', 'image/png', 'application/pdf'}


class SeparationRequestCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = SeparationRequest
        fields = [
            'separation_type', 'reason', 'reason_note', 'request_date', 'proposed_last_working_day',
            'notice_period_days', 'comments', 'document',
        ]

    def validate_notice_period_days(self, value):
        if value < 0:
            raise serializers.ValidationError('Notice period cannot be negative.')
        return value

    def validate_document(self, value):
        if value is None:
            return value
        if value.size > MAX_SEPARATION_DOC_SIZE:
            raise serializers.ValidationError('Document must be under 5 MB.')
        content_type = getattr(value, 'content_type', '')
        if content_type not in ALLOWED_SEPARATION_DOC_TYPES:
            raise serializers.ValidationError('Only PDF, JPG, and PNG documents are accepted.')
        content_error = _validate_file_content(value, content_type)
        if content_error:
            raise serializers.ValidationError(content_error)
        return value

    def validate(self, data):
        request_date = data.get('request_date', self.instance.request_date if self.instance else None)
        last_day     = data.get('proposed_last_working_day', self.instance.proposed_last_working_day if self.instance else None)
        if request_date and last_day and last_day < request_date:
            raise serializers.ValidationError(
                {'proposed_last_working_day': 'Proposed last working day must be on or after the request date.'}
            )

        # Reason/Notice Period only apply to some separation types (see
        # SEPARATION_REASON_APPLICABLE_TYPES's own comment) — required when
        # applicable, silently cleared/zeroed otherwise so a value left over
        # from switching types in the form (or sent by a raw request) never
        # gets saved against a type it doesn't apply to.
        separation_type = data.get('separation_type', self.instance.separation_type if self.instance else None)
        if separation_type in SEPARATION_REASON_APPLICABLE_TYPES:
            reason = data.get('reason', self.instance.reason if self.instance else '')
            if not reason:
                raise serializers.ValidationError({'reason': 'Reason is required for this separation type.'})
            # 'other' alone explains nothing — require the free-text note too.
            if reason == 'other':
                reason_note = data.get('reason_note', self.instance.reason_note if self.instance else '')
                if not reason_note.strip():
                    raise serializers.ValidationError({'reason_note': 'Specify the reason, or pick a different option from the list.'})
            elif 'reason_note' in data or self.instance is None:
                data['reason_note'] = ''
        else:
            if 'reason' in data or self.instance is None:
                data['reason'] = ''
            if 'reason_note' in data or self.instance is None:
                data['reason_note'] = ''

        if separation_type not in SEPARATION_NOTICE_PERIOD_APPLICABLE_TYPES:
            data['notice_period_days'] = 0

        return data


# ─── Separation — KT / Handover Task serializers ──────────────────────────────

class SeparationHandoverTaskSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.SerializerMethodField()
    created_by_name   = serializers.SerializerMethodField()

    class Meta:
        model  = SeparationHandoverTask
        fields = [
            'id', 'task', 'description', 'assigned_to', 'assigned_to_name',
            'due_date', 'is_completed', 'completed_at', 'created_by_name', 'created_at',
        ]

    def get_assigned_to_name(self, obj):
        return obj.assigned_to.full_name if obj.assigned_to_id else ''

    def get_created_by_name(self, obj):
        return obj.created_by.full_name if obj.created_by_id else ''


class SeparationHandoverTaskCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = SeparationHandoverTask
        fields = ['task', 'description', 'assigned_to', 'due_date']

    def validate_task(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Task name is required.')
        return value


# ─── Separation — Clearance serializer ─────────────────────────────────────────

class SeparationClearanceSerializer(serializers.ModelSerializer):
    clearance_type_display = serializers.CharField(source='get_clearance_type_display', read_only=True)
    status_display          = serializers.CharField(source='get_status_display', read_only=True)
    cleared_by_name          = serializers.SerializerMethodField()
    can_action               = serializers.SerializerMethodField()

    class Meta:
        model  = SeparationClearance
        fields = [
            'id', 'clearance_type', 'clearance_type_display', 'status', 'status_display',
            'cleared_by_name', 'remarks', 'actioned_at', 'can_action',
        ]

    def get_cleared_by_name(self, obj):
        return obj.cleared_by.full_name if obj.cleared_by_id else ''

    def get_can_action(self, obj):
        user = _authed_user(self.context)
        if not user or obj.request.employee_id == user.id or obj.status != APPROVAL_PENDING:
            return False
        if _blocked_as_requester(user, obj.request):
            return False
        if has_perm(user, 'separation.approve'):
            return True
        if obj.clearance_type == SEP_CLEARANCE_MANAGER:
            from apps.accounts.services_reporting_line import resolve_manager
            chief = resolve_manager(obj.request.employee)
            return bool(chief and chief.id == user.id)
        return False


# ─── Separation — Settlement (Full & Final) serializer ─────────────────────────

class SeparationSettlementSerializer(serializers.ModelSerializer):
    status_display    = serializers.CharField(source='get_status_display', read_only=True)
    finalized_by_name = serializers.SerializerMethodField()
    can_edit           = serializers.SerializerMethodField()
    can_finalize       = serializers.SerializerMethodField()
    # A negative net_payable_amount is a real, legitimate outcome (e.g. a
    # large advance or a notice-period shortfall the employee must repay) —
    # not something to block outright. UAT-016 flagged both that nothing told
    # the UI this was a recovery (so it rendered a raw negative number,
    # "Rs-1,50,000") AND that it saved with no confirmation at all. is_recovery
    # is a real, HR-set field (not computed) — validate() below requires it to
    # be explicitly true before a negative net_payable_amount can be saved, so
    # it's a deliberate acknowledgment, not an automatic label.

    class Meta:
        model  = SeparationSettlement
        fields = [
            'id',
            'pro_rata_salary',
            'leave_encashment_days', 'leave_encashment_amount',
            'notice_period_required_days', 'notice_period_served_days',
            'notice_period_shortfall_days', 'notice_period_recovery_amount',
            'gratuity_amount', 'statutory_bonus_amount', 'reimbursements_amount',
            'advances_recovery_amount', 'tds_amount',
            'pf_recovery_amount', 'pt_recovery_amount',
            'other_adjustment_amount', 'other_adjustment_note',
            'net_payable_amount', 'is_recovery',
            'status', 'status_display', 'finalized_by_name', 'finalized_at',
            'can_edit', 'can_finalize',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'pro_rata_salary', 'leave_encashment_days', 'leave_encashment_amount',
            'notice_period_required_days', 'notice_period_served_days',
            'notice_period_shortfall_days', 'notice_period_recovery_amount',
            'net_payable_amount', 'status', 'status_display', 'finalized_by_name',
            'finalized_at', 'can_edit', 'can_finalize', 'created_at', 'updated_at',
        ]

    def get_finalized_by_name(self, obj):
        return obj.finalized_by.full_name if obj.finalized_by_id else ''

    def get_can_edit(self, obj):
        user = _authed_user(self.context)
        return bool(user and obj.status == SEP_SETTLEMENT_DRAFT and _has_perm(user, 'payroll.edit'))

    def get_can_finalize(self, obj):
        # Editing the draft is open to Payroll; finalising it is a decision, so the requester rule applies (as on the server).
        user = _authed_user(self.context)
        return self.get_can_edit(obj) and not (user and _blocked_as_requester(user, obj.request))

    # Every manual field here except other_adjustment_amount is documented
    # as a one-directional figure (gratuity/bonus/reimbursements always add,
    # advances/TDS always subtract — see MANUAL_FIELDS' addsToNet in the
    # frontend) — a negative value would silently flip that direction and
    # corrupt net_payable_amount. other_adjustment_amount is deliberately
    # signed (+/-) and excluded from this check.
    def _validate_nonnegative(self, value, label):
        if value is not None and value < 0:
            raise serializers.ValidationError(f'{label} cannot be negative.')
        return value

    def validate_gratuity_amount(self, value):
        return self._validate_nonnegative(value, 'Gratuity')

    def validate_statutory_bonus_amount(self, value):
        return self._validate_nonnegative(value, 'Statutory bonus')

    def validate_reimbursements_amount(self, value):
        return self._validate_nonnegative(value, 'Reimbursements')

    def validate_advances_recovery_amount(self, value):
        return self._validate_nonnegative(value, 'Advances recovery')

    def validate_tds_amount(self, value):
        return self._validate_nonnegative(value, 'TDS')

    def validate_pf_recovery_amount(self, value):
        return self._validate_nonnegative(value, 'PF recovery')

    def validate_pt_recovery_amount(self, value):
        return self._validate_nonnegative(value, 'Professional tax recovery')

    def validate(self, data):
        if self.instance and self.instance.status == SEP_SETTLEMENT_FINALIZED:
            raise serializers.ValidationError('This settlement is already finalized and can no longer be edited.')
        # UAT-016/UAT-017 — TDS (or PF/PT) saved against a much smaller
        # payable produced a nonsensical negative "net payable" with no
        # warning. Unlike advances_recovery/notice_period_recovery_amount
        # (real debts the employee can legitimately owe back, acknowledged
        # via is_recovery below), TDS/PF/PT are all withheld FROM this
        # payment — together they cannot structurally exceed the earnings
        # they're withheld from, so this is always a data-entry mistake,
        # rejected outright rather than something is_recovery can override.
        def merged(name):
            return data[name] if name in data else (getattr(self.instance, name) if self.instance else Decimal('0'))

        statutory_withholdings = merged('tds_amount') + merged('pf_recovery_amount') + merged('pt_recovery_amount')
        if statutory_withholdings:
            gross_earnings = (
                (self.instance.pro_rata_salary if self.instance else Decimal('0'))
                + (self.instance.leave_encashment_amount if self.instance else Decimal('0'))
                + merged('gratuity_amount')
                + merged('statutory_bonus_amount')
                + merged('reimbursements_amount')
                + max(merged('other_adjustment_amount'), Decimal('0'))
            )
            if statutory_withholdings > gross_earnings:
                raise serializers.ValidationError(
                    f'TDS + PF + PT (₹{statutory_withholdings}) cannot exceed the gross earnings '
                    f'(₹{gross_earnings}) they are withheld from.'
                )

        # Any OTHER cause of a negative net (advances recovery, notice-period
        # shortfall, a negative other_adjustment) is a real, legitimate
        # outcome — not blocked, but it must be an explicit, acknowledged
        # choice: is_recovery has to be set True in the same request, not
        # inferred automatically from the sign of the total.
        if self.instance:
            from .services_settlement import compute_net_payable, negative_net_message

            net = compute_net_payable(self.instance, data)
            is_recovery = data.get('is_recovery', self.instance.is_recovery)
            if net < 0 and not is_recovery:
                raise serializers.ValidationError({'is_recovery': negative_net_message(net)})
        return data


# ─── Separation — Document serializer ──────────────────────────────────────────

class SeparationDocumentSerializer(serializers.ModelSerializer):
    document_type_display = serializers.CharField(source='get_document_type_display', read_only=True)
    uploaded_by_name        = serializers.SerializerMethodField()
    file_url                = serializers.SerializerMethodField()

    class Meta:
        model  = SeparationDocument
        fields = ['id', 'document_type', 'document_type_display', 'file_url', 'uploaded_by_name', 'created_at']

    def get_uploaded_by_name(self, obj):
        return obj.uploaded_by.full_name if obj.uploaded_by_id else ''

    def get_file_url(self, obj):
        request = self.context.get('request')
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url


class SeparationDocumentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = SeparationDocument
        fields = ['document_type', 'file']

    def validate_file(self, value):
        if value.size > MAX_SEPARATION_DOC_SIZE:
            raise serializers.ValidationError('Document must be under 5 MB.')
        content_type = getattr(value, 'content_type', '')
        if content_type not in ALLOWED_SEPARATION_DOC_TYPES:
            raise serializers.ValidationError('Only PDF, JPG, and PNG documents are accepted.')
        content_error = _validate_file_content(value, content_type)
        if content_error:
            raise serializers.ValidationError(content_error)
        return value


# ─── Separation — Activity serializer ──────────────────────────────────────────

class SeparationActivitySerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()
    actor_role = serializers.SerializerMethodField()

    class Meta:
        model  = SeparationActivity
        fields = ['id', 'message', 'actor_name', 'actor_role', 'created_at']

    def get_actor_name(self, obj):
        return obj.actor.full_name if obj.actor_id else 'System'

    def get_actor_role(self, obj):
        return _actor_group(obj.actor) if obj.actor_id else 'system'


# ─── HR Help ────────────────────────────────────────────────────────────────────

class HRHelpRequestSerializer(serializers.ModelSerializer):
    request_ref        = serializers.SerializerMethodField()
    submitted_by_name   = serializers.SerializerMethodField()
    topic_display       = serializers.CharField(source='get_topic_display', read_only=True)
    priority_display    = serializers.CharField(source='get_priority_display', read_only=True)
    status_display      = serializers.CharField(source='get_status_display', read_only=True)
    assigned_to_name     = serializers.SerializerMethodField()
    change_label         = serializers.SerializerMethodField()
    change_needs_system_admin = serializers.SerializerMethodField()
    change_is_sensitive  = serializers.SerializerMethodField()
    submitted_by_code    = serializers.SerializerMethodField()
    change_suggested_key = serializers.SerializerMethodField()

    class Meta:
        model  = HRHelpRequest
        fields = [
            'id', 'request_ref', 'topic', 'topic_display', 'priority', 'priority_display',
            'message', 'status', 'status_display', 'response',
            'submitted_by_name', 'assigned_to_name', 'created_at', 'updated_at', 'resolved_at',
            'change_field', 'change_label', 'change_old_value', 'change_new_value', 'change_decision', 'change_applied_at',
            'change_needs_system_admin', 'change_is_sensitive', 'submitted_by_code', 'change_suggested_key',
        ]

    def get_change_suggested_key(self, obj: HRHelpRequest) -> str:
        """For an older, still open profile correction without a stored value: the field it is about, so HR can type the new value."""
        if obj.change_decision or obj.status == 'resolved':
            return ''
        spec = suggested_spec(obj)
        return spec.key if spec else ''

    def get_submitted_by_code(self, obj: HRHelpRequest) -> str:
        return obj.submitted_by.employee_id if obj.submitted_by_id else ''

    def get_change_label(self, obj: HRHelpRequest) -> str:
        spec = spec_for_key(obj.change_field)
        return spec.label if spec else ''

    def get_change_is_sensitive(self, obj: HRHelpRequest) -> bool:
        spec = spec_for_key(obj.change_field)
        return bool(spec and spec.is_sensitive)

    def get_change_needs_system_admin(self, obj: HRHelpRequest) -> bool:
        spec = spec_for_key(obj.change_field)
        return bool(spec and spec.full_access_only)

    def get_request_ref(self, obj: HRHelpRequest) -> str:
        if obj.request_number is None:
            return ''
        return f'HR-{obj.request_number:05d}'

    def get_submitted_by_name(self, obj: HRHelpRequest) -> str:
        return obj.submitted_by.full_name if obj.submitted_by_id else ''

    def get_assigned_to_name(self, obj: HRHelpRequest) -> str:
        return obj.assigned_to.full_name if obj.assigned_to_id else ''


class HRHelpRequestCreateSerializer(serializers.ModelSerializer):
    # The new value for a profile field that HR can apply in one step; required for those fields, ignored for every other ticket.
    change_new_value = serializers.CharField(required=False, allow_blank=True, write_only=True)

    class Meta:
        model  = HRHelpRequest
        fields = ['topic', 'priority', 'message', 'change_new_value']

    def validate_message(self, value):
        value = value.strip()
        if len(value) < 10:
            raise serializers.ValidationError('Please describe your question or request in at least 10 characters.')
        return value

    def validate(self, attrs):
        if attrs.get('topic') == 'profile_correction':
            problem = profile_correction_problem(attrs.get('message', ''))
            if problem:
                raise serializers.ValidationError({'message': problem})
            attrs.update(self._structured_change(attrs))
        else:
            attrs.pop('change_new_value', None)
        return attrs

    def _structured_change(self, attrs) -> dict:
        """For a field HR can apply in one step: which field, its current value, and the cleaned new value."""
        section, field, _reason = parse_profile_correction(attrs.get('message', ''))
        spec = spec_for_label(section, field)
        if spec is None:
            return {'change_new_value': ''}
        request = self.context.get('request')
        try:
            new_value = clean_new_value(request.user, spec, attrs.get('change_new_value', ''))
        except ProfileChangeError as exc:
            raise serializers.ValidationError({'change_new_value': exc.message}) from None
        return {'change_field': spec.key, 'change_old_value': display_current(request.user, spec), 'change_new_value': new_value}


class HRHelpRequestRespondSerializer(serializers.ModelSerializer):
    """HR-side update — status + an optional response note. Never touches
    topic/priority/message, which belong to the submitter's original
    request."""
    class Meta:
        model  = HRHelpRequest
        fields = ['status', 'response', 'assigned_to']

    def validate(self, attrs):
        new_status = attrs.get('status', getattr(self.instance, 'status', None))
        # A response is optional while a ticket is open/in-progress, but
        # resolving it with no explanation leaves the employee with nothing
        # telling them how their request was actually addressed.
        if new_status == HR_HELP_RESOLVED:
            response = attrs.get('response', getattr(self.instance, 'response', '') or '')
            if not response.strip():
                raise serializers.ValidationError({
                    'response': 'Enter a response explaining the resolution before marking this request resolved.',
                })
        return attrs


MAX_EMPLOYEE_DOCUMENT_SIZE = 5 * 1024 * 1024


def _checked_employee_document(value):
    """PDF, JPG or PNG checked against the file's real content, at most 5 MB."""
    if value.size > MAX_EMPLOYEE_DOCUMENT_SIZE:
        raise serializers.ValidationError('Document must be under 5 MB.')
    content_type = getattr(value, 'content_type', '')
    if content_type not in ALLOWED_MIME_TYPES:
        raise serializers.ValidationError('Only PDF, JPG, and PNG documents are accepted.')
    content_error = _validate_file_content(value, content_type)
    if content_error:
        raise serializers.ValidationError(content_error)
    return value


class EmployeeDocumentSubmissionSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    status_display    = serializers.CharField(source='get_status_display', read_only=True)
    file_url          = serializers.SerializerMethodField()
    # Always 'submission' here; onboarding documents merged into the list are flagged 'onboarding'.
    source            = serializers.SerializerMethodField()
    title             = serializers.SerializerMethodField()

    class Meta:
        model  = EmployeeDocumentSubmission
        fields = [
            'id', 'source', 'title', 'category', 'category_display', 'file_name', 'file_url', 'expiry_date',
            'tax_item', 'reference_number',
            'status', 'status_display', 'submitted_at', 'reviewed_at', 'created_at', 'updated_at',
        ]

    def get_file_url(self, obj: EmployeeDocumentSubmission) -> str | None:
        # Short-lived signed URL (private storage) — null for rows submitted
        # before files were stored.
        return obj.file.url if obj.file else None

    def get_source(self, obj: EmployeeDocumentSubmission) -> str:
        return 'submission'

    def get_title(self, obj: EmployeeDocumentSubmission) -> str:
        # Self-submitted documents have no configured document type, so the title is what the employee uploaded.
        return obj.file_name


class EmployeeDocumentSubmissionCreateSerializer(serializers.ModelSerializer):
    file = serializers.FileField(required=True, allow_empty_file=False)
    # Optional when `tax_item` is given — proof for a tax declaration item is always 'tax_proof'.
    category = serializers.ChoiceField(choices=EmployeeDocumentSubmission._meta.get_field('category').choices, required=False)

    class Meta:
        model  = EmployeeDocumentSubmission
        fields = ['category', 'file', 'expiry_date', 'tax_item', 'reference_number']

    def validate_tax_item(self, value):
        from apps.payroll.tax_declaration_schema import AMOUNT_KEYS
        if value and value not in AMOUNT_KEYS | {'HRA'}:
            raise serializers.ValidationError('This is not an item of the tax declaration.')
        return value

    def validate_reference_number(self, value):
        return value.strip()

    def validate(self, attrs):
        if attrs.get('tax_item'):
            attrs['category'] = EMP_DOC_TAX_PROOF
        elif not attrs.get('category'):
            raise serializers.ValidationError({'category': 'Please choose a document category.'})
        return attrs

    def validate_file(self, value):
        return _checked_employee_document(value)

    def create(self, validated_data):
        # The display name is always the uploaded file's own name — never client-supplied separately.
        validated_data['file_name'] = validated_data['file'].name[:255]
        return super().create(validated_data)


class EmployeeDocumentSubmissionEditSerializer(serializers.Serializer):
    """What an employee may change on a document HR has not verified. Only what is sent changes. Proof of a tax declaration keeps its
    category, and a submitted form cannot carry "no date", so an empty expiry date means the document has none."""
    file = serializers.FileField(required=False, allow_empty_file=False)
    category = serializers.ChoiceField(choices=EmployeeDocumentSubmission._meta.get_field('category').choices, required=False)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    reference_number = serializers.CharField(required=False, allow_blank=True, max_length=60)

    def to_internal_value(self, data):
        sent = {key: data[key] for key in self.fields if key in data}
        if sent.get('expiry_date') == '':
            sent['expiry_date'] = None
        return super().to_internal_value(sent)

    def validate_file(self, value):
        return _checked_employee_document(value)


class DocumentFileSerializer(serializers.Serializer):
    file = serializers.FileField(allow_empty_file=False)

    def validate_file(self, value):
        return _checked_employee_document(value)
