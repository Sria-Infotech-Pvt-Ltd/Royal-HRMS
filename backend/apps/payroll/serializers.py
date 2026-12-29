import re
from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from .tax_declaration_schema import DETAILS_KEY
from .tax_declaration_validation import validate_declared_investments
from .models import (
    PayrollSettings,
    StatutoryConfig,
    SalaryStructure,
    SalaryComponent,
    BranchPayrollConfig,
    EmployeeSalaryConfig,
    PayrollCycle,
    ManagerAttendanceApproval,
    EmployeePayslip,
    PayslipQuery,
    PayrollAdjustment,
    EmployeeTaxDeclaration,
    PayComponent,
    BASIC_PAY_EDITOR_LINE_CODES,
)

# Written by the payroll engine (services_payroll_engine); read-only through the API.
_ENGINE_PAYSLIP_FIELDS = (
    'vpf_employee', 'pf_eps_employer', 'pf_epf_employer', 'edli_employer', 'pf_admin_employer', 'gratuity_provision',
    'employer_contributions_total', 'statutory_wages', 'pf_wage_base', 'calculation_details', 'calculation_version',
    'is_outdated', 'outdated_reason',
)


class PayrollSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayrollSettings
        fields = [
            'id',
            'cycle_start_day',
            'cycle_end_day',
            'pay_day',
            'approval_levels',
            'employee_query_window_hours',
            'default_working_days_per_month',
            'enable_reimbursements',
            'enable_bonuses',
            # Only a settings admin may change these two (PayrollSettingsView.put).
            'committee_approval_enabled',
            'committee_l1_required_approvals',
            'separate_payroll_release_required',
            'basic_pay_visible_lines',
            'eps_rate',
            'edli_rate',
            'edli_wage_ceiling',
            'epf_admin_rate',
            # The payroll engine stores each payslip's gratuity provision (EmployeePayslip.gratuity_provision); this
            # rate is what it applies.
            'gratuity_rate',
            # Rules for the new salary-slip engine (Payroll setup > Settings).
            'payroll_based_on',
            'include_holidays_in_total_working_days',
            'payment_days_divisor',
            'accounting_enabled', 'payroll_payable_account', 'bank_account_code', 'rounding_account_code', 'journal_group_by',
            'max_working_hours_against_timesheet',
            'daily_wages_fraction_for_half_day',
            'unmarked_day_rule',
            'email_salary_slip_to_employee',
            'password_protect_slip_pdf',
            'slip_password_pattern',
            'formula_rounding',
            'net_pay_rounding',
            'shadow_tolerance',
            'shadow_component_map',
            # The ctc_includes_* columns are no longer exposed: employer contributions are always paid on top of CTC
            # (services_ctc_breakdown.EMPLOYER_COSTS_ON_TOP). The columns stay in the table with their last values.
            'created_at',
            'updated_at',
        ]
        # The EDLI wage ceiling is dated statutory data (services_pf_rules: 15,000, then 25,000 from 17 Sep 2026); the
        # engine no longer reads this field, so it is shown but cannot be edited.
        read_only_fields = ['id', 'edli_wage_ceiling', 'created_at', 'updated_at']

    def validate_daily_wages_fraction_for_half_day(self, value):
        if value is None or not (0 <= value <= 1):
            raise serializers.ValidationError('Use a fraction between 0 and 1 (0.5 = half a day is paid).')
        return value

    def validate_basic_pay_visible_lines(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError('Visible pay breakup rows must be a list of line codes.')
        if any(not isinstance(code, str) or code not in BASIC_PAY_EDITOR_LINE_CODES for code in value):
            raise serializers.ValidationError('The list contains an unknown pay breakup line.')
        if len(set(value)) != len(value):
            raise serializers.ValidationError('Visible pay breakup rows must not contain duplicates.')
        return value

    def validate_committee_l1_required_approvals(self, value):
        from apps.payroll.services_committee import MAX_REQUIRED_APPROVALS
        if not 1 <= value <= MAX_REQUIRED_APPROVALS:
            raise serializers.ValidationError(f'Committee approvals needed must be between 1 and {MAX_REQUIRED_APPROVALS}.')
        return value

    def validate_eps_rate(self, value):
        if value is not None and not (0 < value <= 100):
            raise serializers.ValidationError('EPS rate must be between 0.01 and 100.')
        return value

    def validate_edli_rate(self, value):
        if value is not None and not (0 < value <= 100):
            raise serializers.ValidationError('EDLI rate must be between 0.01 and 100.')
        return value

    def validate_epf_admin_rate(self, value):
        if value is not None and not (0 <= value <= 100):
            raise serializers.ValidationError('EPF admin rate must be between 0 and 100.')
        return value

    def validate_edli_wage_ceiling(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError('EDLI wage ceiling must be greater than 0.')
        return value

    def validate(self, data):
        start = data.get('cycle_start_day', getattr(self.instance, 'cycle_start_day', None))
        end = data.get('cycle_end_day', getattr(self.instance, 'cycle_end_day', None))
        pay = data.get('pay_day', getattr(self.instance, 'pay_day', None))
        for field, val in [('cycle_start_day', start), ('cycle_end_day', end), ('pay_day', pay)]:
            if val is not None and not (1 <= val <= 31):
                raise serializers.ValidationError({field: 'Must be between 1 and 31.'})
        return data


class StatutoryConfigSerializer(serializers.ModelSerializer):
    state_name = serializers.CharField(source='state.name', read_only=True)
    state_code = serializers.CharField(source='state.code', read_only=True)

    class Meta:
        model = StatutoryConfig
        fields = [
            'id',
            'state',
            'state_name',
            'state_code',
            'deduction_free_gross_limit',
            'pt_applicable',
            'pt_slabs',
            'esi_applicable',
            'esi_wage_ceiling',
            'esi_employee_rate',
            'esi_employer_rate',
            'esi_daily_wage_exemption_threshold',
            'lwf_applicable',
            'lwf_employee_amount',
            'lwf_employer_amount',
            'lwf_frequency',
            'lwf_due_months',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'state_name', 'state_code', 'created_at', 'updated_at']

    def validate_lwf_due_months(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError('lwf_due_months must be a list of month numbers.')
        for month in value:
            if not isinstance(month, int) or isinstance(month, bool) or not (1 <= month <= 12):
                raise serializers.ValidationError('Each due month must be an integer between 1 and 12.')
        if len(set(value)) != len(value):
            raise serializers.ValidationError('Due months must not contain duplicates.')
        return value

    def validate_esi_wage_ceiling(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('ESI wage ceiling cannot be negative.')
        return value

    def validate_deduction_free_gross_limit(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('The salary limit for deductions cannot be negative.')
        return value

    def validate_esi_employee_rate(self, value):
        if value is not None and not (0 <= value <= 100):
            raise serializers.ValidationError('ESI employee rate must be between 0 and 100.')
        return value

    def validate_esi_employer_rate(self, value):
        if value is not None and not (0 <= value <= 100):
            raise serializers.ValidationError('ESI employer rate must be between 0 and 100.')
        return value

    def validate_lwf_employee_amount(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('LWF employee amount cannot be negative.')
        return value

    def validate_lwf_employer_amount(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('LWF employer amount cannot be negative.')
        return value

    def validate_pt_slabs(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError('pt_slabs must be a list of slabs.')
        prev_min = None
        for i, slab in enumerate(value):
            if not isinstance(slab, dict):
                raise serializers.ValidationError(f'Slab {i + 1} must be an object with min/max/amount.')
            slab_min, slab_max, amount = slab.get('min'), slab.get('max'), slab.get('amount')
            if not isinstance(slab_min, (int, float)) or isinstance(slab_min, bool) or slab_min < 0:
                raise serializers.ValidationError(f'Slab {i + 1}: min must be a non-negative number.')
            if slab_max is not None and (not isinstance(slab_max, (int, float)) or isinstance(slab_max, bool)):
                raise serializers.ValidationError(f'Slab {i + 1}: max must be a number or left blank for no upper limit.')
            if slab_max is not None and slab_max <= slab_min:
                raise serializers.ValidationError(f'Slab {i + 1}: max must be greater than min.')
            if not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount < 0:
                raise serializers.ValidationError(f'Slab {i + 1}: PT amount must be a non-negative number.')
            if prev_min is not None and slab_min < prev_min:
                raise serializers.ValidationError('Slabs must be ordered by ascending min.')
            prev_min = slab_min
        return value

    def validate(self, data):
        frequency = data.get('lwf_frequency', getattr(self.instance, 'lwf_frequency', StatutoryConfig.LWF_MONTHLY))
        due_months = data.get('lwf_due_months', getattr(self.instance, 'lwf_due_months', None) or [])
        if frequency == StatutoryConfig.LWF_ANNUAL and len(due_months) != 1:
            raise serializers.ValidationError({
                'lwf_due_months': 'Annual LWF requires exactly one due month.',
            })
        if frequency == StatutoryConfig.LWF_HALFYEARLY and len(set(due_months)) != 2:
            raise serializers.ValidationError({
                'lwf_due_months': 'Half-yearly LWF requires exactly two distinct due months.',
            })
        return data


class SalaryComponentSerializer(serializers.ModelSerializer):
    effective_from = serializers.DateField(read_only=True)
    reset_override = serializers.BooleanField(read_only=True)
    affected_employee_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = SalaryComponent
        fields = [
            'id',
            'code',
            'name',
            'component_type',
            'calculation_type',
            'value',
            'is_taxable',
            'is_active',
            'order',
            'wage_treatment',
            'effective_from',
            'reset_override',
            'affected_employee_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'code', 'effective_from', 'reset_override', 'created_at', 'updated_at']

    def validate(self, data):
        value = data.get('value', getattr(self.instance, 'value', None))
        calc_type = data.get('calculation_type', getattr(self.instance, 'calculation_type', None))
        if value is not None:
            if value < 0:
                raise serializers.ValidationError({'value': 'Value cannot be negative.'})
            if calc_type in (
                'percentage_of_ctc',
                'percentage_of_basic',
                'percentage_of_basic_plus_da',
                'percentage_of_gross',
            ) and value > 100:
                raise serializers.ValidationError({'value': 'Percentage cannot exceed 100.'})
        component_type = data.get('component_type', getattr(self.instance, 'component_type', None))
        if component_type == SalaryComponent.TYPE_DEDUCTION and data.get('wage_treatment'):
            raise serializers.ValidationError({'wage_treatment': 'Only earnings count towards statutory wages.'})
        return data


class SalaryComponentEditScopeSerializer(serializers.Serializer):
    """Which change a component edit replaces: the one dated `replaces_effective_from`, the date the person edited.
    Left out, the edit is added as one more change and nothing is replaced. `keep_current_settings` applies when the
    edit moves to a later date: the replaced settings then stay in effect until that date instead of being removed."""

    replaces_effective_from = serializers.DateField(required=False, allow_null=True)
    keep_current_settings = serializers.BooleanField(required=False, default=False)


class CompanyAllowanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayComponent
        fields = [
            'id',
            'code',
            'name',
            'payslip_label',
            'is_taxable',
            'is_active',
            'display_order',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'code', 'created_at', 'updated_at']

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Allowance name is required.')
        duplicate = PayComponent.objects.filter(
            is_company_allowance=True, name__iexact=value,
        )
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError('An allowance with this name already exists.')
        return value


class SalaryStructureSerializer(serializers.ModelSerializer):
    components = serializers.SerializerMethodField()

    def get_components(self, obj):
        from apps.payroll.services_salary_structure import (
            affected_employee_count,
            structure_component_configurations,
        )

        as_of = self.context.get('effective_as_of')
        include_future = self.context.get('include_future', as_of is None)
        configurations = structure_component_configurations(
            obj,
            as_of=as_of,
            include_future=include_future,
        )
        employee_count = affected_employee_count(obj)
        for config in configurations:
            config['affected_employee_count'] = employee_count
        return SalaryComponentSerializer(configurations, many=True).data

    class Meta:
        model = SalaryStructure
        fields = [
            'id',
            'name',
            'description',
            'is_default',
            'is_active',
            'components',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class SalaryStructureListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views — no nested components."""

    class Meta:
        model = SalaryStructure
        fields = ['id', 'name', 'description', 'is_default', 'is_active', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class BranchPayrollConfigSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.branch_name', read_only=True)
    branch_state = serializers.CharField(source='branch.state.name', read_only=True)
    structure_name = serializers.CharField(source='salary_structure.name', read_only=True)

    class Meta:
        model = BranchPayrollConfig
        fields = [
            'id',
            'branch',
            'branch_name',
            'branch_state',
            'salary_structure',
            'structure_name',
            'pf_applicable',
            'pf_applicability',
            'pf_employee_rate',
            'pf_employer_rate',
            'pf_contribution_basis',
            'pf_wage_ceiling',
            'pf_effective_from',
            'override_reason',
            'created_at',
            'updated_at',
        ]
        # PF values change only through the dated, validated and audited company code PF endpoint
        # (views/company_code_pf.py); this serializer assigns the salary structure. employer_pf_in_ctc is no longer
        # exposed: employer PF is always paid on top of CTC.
        read_only_fields = [
            'id', 'branch_name', 'branch_state', 'structure_name', 'pf_applicable', 'pf_applicability',
            'pf_employee_rate', 'pf_employer_rate', 'pf_contribution_basis', 'pf_wage_ceiling',
            'pf_effective_from', 'override_reason', 'created_at', 'updated_at',
        ]


class EmployeeSalaryConfigSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    structure_name = serializers.CharField(source='salary_structure.name', read_only=True)
    resolved_salary_structure = serializers.SerializerMethodField()
    monthly_ctc = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    reason_display = serializers.CharField(source='get_reason_display', read_only=True)
    # The employee's own tax-regime election (their most recent declaration) — shown, never edited, in the
    # Basic pay dialog because the employee elects it once per financial year.
    employee_tax_regime = serializers.SerializerMethodField()
    # Snapshot strings, not a nested serializer — a promotion record's own
    # designation/role fields are themselves already immutable snapshots
    # (see PromotionRecord's docstring), so echoing them back here needs no
    # extra query beyond the FK's own values.
    linked_promotion_designation = serializers.CharField(
        source='linked_promotion.new_designation', read_only=True, default=None,
    )
    linked_promotion_effective_date = serializers.DateField(
        source='linked_promotion.effective_date', read_only=True, default=None,
    )

    class Meta:
        model = EmployeeSalaryConfig
        # The start-date rules (and their messages) are in services_salary_revision_rules; the database constraint stays
        # as the last guard. DRF's own check would refuse replacing a record that starts on the same day.
        validators = []
        fields = [
            'id',
            'employee',
            'employee_name',
            'employee_id_code',
            'annual_ctc',
            'monthly_ctc',
            'salary_structure',
            'structure_name',
            'resolved_salary_structure',
            'effective_from',
            'reason',
            'reason_display',
            'reason_note',
            'linked_promotion',
            'linked_promotion_designation',
            'linked_promotion_effective_date',
            'pay_scale_group',
            'pay_scale_level',
            'basic_percent',
            'earnings_override',
            'annual_variable_pay',
            'employee_tax_regime',
            'is_active',
            'is_superseded',
            'is_historical_correction',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            # Which record is the latest, or was replaced, follows from saving (services_salary_assignment), never from input.
            'is_active', 'is_superseded', 'is_historical_correction',
            'id', 'employee_name', 'employee_id_code', 'employee_tax_regime',
            'structure_name', 'monthly_ctc', 'reason_display',
            'resolved_salary_structure',
            'linked_promotion_designation', 'linked_promotion_effective_date',
            'created_at', 'updated_at',
        ]

    def get_employee_tax_regime(self, obj):
        declaration = obj.employee.tax_declarations.order_by('-financial_year_start').first()
        return declaration.tax_regime if declaration else ''

    def get_resolved_salary_structure(self, obj):
        if obj.salary_structure_id:
            return str(obj.salary_structure_id)
        branch_structure_id = BranchPayrollConfig.objects.filter(
            branch__branch_name=obj.employee.branch,
            salary_structure__is_active=True,
        ).values_list('salary_structure_id', flat=True).first()
        if branch_structure_id:
            return str(branch_structure_id)
        default_id = SalaryStructure.objects.filter(is_default=True, is_active=True).values_list('id', flat=True).first()
        return str(default_id) if default_id else None

    def validate_annual_ctc(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError('Annual CTC must be greater than 0.')
        return value

    def validate_annual_variable_pay(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('Annual variable pay cannot be negative.')
        ctc = self.initial_data.get('annual_ctc', getattr(self.instance, 'annual_ctc', None))
        try:
            ctc = Decimal(str(ctc)) if ctc not in (None, '') else None
        except (InvalidOperation, ValueError):
            ctc = None
        if value is not None and ctc is not None and value > ctc:
            raise serializers.ValidationError('Annual variable pay cannot exceed the annual CTC.')
        return value

    def validate_pay_scale_group(self, value):
        if value and not re.fullmatch(r'L[1-5]', value):
            raise serializers.ValidationError('Pay scale group must be L1 to L5.')
        return value

    def validate_pay_scale_level(self, value):
        if value and not re.fullmatch(r'0[1-4]', value):
            raise serializers.ValidationError('Pay scale level must be 01 to 04.')
        return value

    def validate_basic_percent(self, value):
        if value not in (40, 45, 50):
            raise serializers.ValidationError('Basic must be 40%, 45% or 50% of CTC.')
        return value

    def validate_earnings_override(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('Overrides must be an object of monthly amounts.')
        allowed = set(EmployeeSalaryConfig.OVERRIDABLE_EARNINGS)
        structure = self.initial_data.get('salary_structure')
        if not structure and self.instance:
            structure = self.instance.salary_structure_id
        if structure:
            allowed.update(
                SalaryComponent.objects.filter(structure_id=structure).values_list('code', flat=True)
            )
        cleaned = {}
        for key, amount in value.items():
            if key not in allowed:
                raise serializers.ValidationError(f'{key} cannot be overridden.')
            try:
                number = float(amount)
            except (TypeError, ValueError):
                raise serializers.ValidationError(f'{key} must be a number.')
            if number < 0:
                raise serializers.ValidationError(f'{key} cannot be negative.')
            cleaned[key] = round(number)
        return cleaned

    def validate(self, attrs):
        # linked_promotion must belong to the same employee this config is
        # being assigned to — otherwise a crafted request could tag one
        # employee's CTC revision as "for" a completely different
        # employee's promotion.
        linked_promotion = attrs.get('linked_promotion')
        employee = attrs.get('employee') or getattr(self.instance, 'employee', None)
        if linked_promotion is not None and employee is not None and linked_promotion.employee_id != employee.id:
            raise serializers.ValidationError({
                'linked_promotion': "That promotion record doesn't belong to this employee.",
            })
        return attrs


class PayrollCycleSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True)
    l1_approver_name = serializers.CharField(
        source='attendance_approved_by_l1.full_name', read_only=True,
    )
    l2_approver_name = serializers.CharField(
        source='attendance_approved_by_l2.full_name', read_only=True,
    )
    cancelled_by_name = serializers.CharField(source='cancelled_by.full_name', read_only=True)
    processed_by_name = serializers.CharField(source='processed_by.full_name', read_only=True, default=None)
    payslip_count = serializers.SerializerMethodField()
    branch_name = serializers.CharField(source='branch.branch_name', read_only=True)

    class Meta:
        model = PayrollCycle
        fields = [
            'id',
            'cycle_start',
            'cycle_end',
            'pay_date',
            'status',
            'payroll_method',
            'branch',
            'branch_name',
            'created_by',
            'created_by_name',
            'attendance_approved_by_l1',
            'l1_approver_name',
            'attendance_approved_by_l2',
            'l2_approver_name',
            'attendance_l1_approved_at',
            'attendance_l2_approved_at',
            'hr_self_approved_at',
            'processed_by',
            'processed_by_name',
            'processed_at',
            'committee_l1_approved_at',
            'query_window_closes_at',
            'paid_at',
            'cancelled_at',
            'cancelled_by',
            'cancelled_by_name',
            'cancellation_reason',
            'notes',
            'payslip_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            # payroll_method is set by the server only (services_payroll_method): attendance free for every new run.
            'id', 'status', 'payroll_method', 'branch_name',
            'created_by', 'created_by_name',
            'attendance_approved_by_l1', 'l1_approver_name',
            'attendance_approved_by_l2', 'l2_approver_name',
            'attendance_l1_approved_at', 'attendance_l2_approved_at',
            'processed_by', 'processed_by_name', 'processed_at', 'committee_l1_approved_at',
            'query_window_closes_at', 'paid_at',
            'cancelled_at', 'cancelled_by', 'cancelled_by_name', 'cancellation_reason',
            'payslip_count', 'created_at', 'updated_at',
        ]

    def get_payslip_count(self, obj):
        return obj.payslips.count()


class ManagerAttendanceApprovalSerializer(serializers.ModelSerializer):
    manager_name = serializers.CharField(source='manager.full_name', read_only=True)
    manager_email = serializers.CharField(source='manager.email', read_only=True)
    # Set when a super admin signed this row for the manager (apps.payroll.attendance_override); null when the manager did.
    approved_on_behalf_by_name = serializers.CharField(source='approved_on_behalf_by.full_name', read_only=True, default=None)

    class Meta:
        model = ManagerAttendanceApproval
        fields = [
            'id',
            'cycle',
            'manager',
            'manager_name',
            'manager_email',
            'approved_at',
            'self_approved_at',
            'approved_on_behalf_by_name',
            'note',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'cycle', 'manager', 'manager_name', 'manager_email',
            'created_at', 'updated_at',
        ]


class EmployeePayslipSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    department = serializers.CharField(source='employee.department', read_only=True)
    branch = serializers.CharField(source='employee.branch', read_only=True)
    cycle_start = serializers.DateField(source='cycle.cycle_start', read_only=True)
    cycle_end = serializers.DateField(source='cycle.cycle_end', read_only=True)
    pay_date = serializers.DateField(source='cycle.pay_date', read_only=True)
    structure_name = serializers.CharField(source='salary_structure.name', read_only=True, default=None)
    open_query_count = serializers.SerializerMethodField()
    # How its run was calculated: attendance figures (LOP, paid days) apply only to a historical attendance-based run.
    payroll_method = serializers.CharField(source='cycle.payroll_method', read_only=True)

    class Meta:
        model = EmployeePayslip
        fields = [
            'id',
            'cycle',
            'payroll_method',
            'cycle_start',
            'cycle_end',
            'pay_date',
            'employee',
            'employee_name',
            'employee_id_code',
            'department',
            'branch',
            'salary_structure',
            'structure_name',
            'annual_ctc',
            'monthly_ctc',
            'basic',
            'hra',
            'special_allowance',
            'other_earnings',
            'other_deductions',
            'reimbursements',
            'bonus',
            'bonus_breakdown',
            'gross_earnings',
            'total_working_days',
            'lop_days',
            'lop_deduction',
            'pf_employee',
            'pf_employer',
            'esi_employee',
            'esi_employer',
            'pt_deduction',
            'lwf_employee',
            'lwf_employer',
            'income_tax',
            'adjustments_earning',
            'adjustments_deduction',
            'total_deductions',
            'net_pay',
            *_ENGINE_PAYSLIP_FIELDS,
            'status',
            'payslip_pdf',
            'sent_at',
            'query_deadline',
            'paid_at',
            'open_query_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'employee_name', 'employee_id_code', 'department', 'branch',
            'cycle_start', 'cycle_end', 'pay_date',
            'gross_earnings', 'lop_deduction', 'total_deductions', 'net_pay',
            *_ENGINE_PAYSLIP_FIELDS,
            'status', 'payslip_pdf', 'sent_at', 'query_deadline', 'paid_at',
            'open_query_count', 'created_at', 'updated_at',
        ]

    def get_open_query_count(self, obj):
        return obj.queries.filter(status=PayslipQuery.STATUS_OPEN).count()


class PayrollAdjustmentSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_code = serializers.CharField(source='employee.employee_id', read_only=True)
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True)

    class Meta:
        model = PayrollAdjustment
        fields = (
            'id', 'employee', 'employee_name', 'employee_code',
            'month', 'type', 'label', 'amount',
            'created_by', 'created_by_name', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'created_by', 'created_by_name', 'created_at', 'updated_at')

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Amount must be greater than zero.')
        return value

    def validate_month(self, value):
        # Normalise to first of the month
        return value.replace(day=1)


class PayslipQuerySerializer(serializers.ModelSerializer):
    raised_by_name = serializers.CharField(source='raised_by.full_name', read_only=True)
    resolved_by_name = serializers.CharField(source='resolved_by.full_name', read_only=True)
    # What the person answering needs beside the question: whose payslip, which period, its net pay and where it stands.
    employee_id_code = serializers.CharField(source='payslip.employee.employee_id', read_only=True)
    branch_name = serializers.CharField(source='payslip.cycle.branch.branch_name', read_only=True)
    cycle_start = serializers.DateField(source='payslip.cycle.cycle_start', read_only=True)
    cycle_end = serializers.DateField(source='payslip.cycle.cycle_end', read_only=True)
    net_pay = serializers.DecimalField(source='payslip.net_pay', max_digits=12, decimal_places=2, read_only=True)
    payslip_status = serializers.CharField(source='payslip.status', read_only=True)
    query_deadline = serializers.DateTimeField(source='payslip.query_deadline', read_only=True)

    class Meta:
        model = PayslipQuery
        fields = [
            'id',
            'payslip',
            'raised_by',
            'raised_by_name',
            'employee_id_code',
            'branch_name',
            'cycle_start',
            'cycle_end',
            'net_pay',
            'payslip_status',
            'query_deadline',
            'description',
            'status',
            'resolved_by',
            'resolved_by_name',
            'resolution_note',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'raised_by', 'raised_by_name', 'status',
            'resolved_by', 'resolved_by_name', 'created_at', 'updated_at',
        ]


class EmployeeTaxDeclarationSerializer(serializers.ModelSerializer):
    employee_name    = serializers.CharField(source='employee.full_name', read_only=True)
    tax_regime_display = serializers.CharField(source='get_tax_regime_display', read_only=True)
    status_display    = serializers.CharField(source='get_status_display', read_only=True)
    financial_year    = serializers.SerializerMethodField()
    approved_by_name  = serializers.SerializerMethodField()
    deduction_summary = serializers.SerializerMethodField()

    class Meta:
        model  = EmployeeTaxDeclaration
        fields = [
            'id', 'employee_name', 'financial_year_start', 'financial_year',
            'tax_regime', 'tax_regime_display', 'declared_investments', 'deduction_summary',
            'status', 'status_display', 'submitted_at', 'approved_at', 'approved_by_name',
            'created_at', 'updated_at',
        ]

    def get_deduction_summary(self, obj: EmployeeTaxDeclaration) -> dict[str, float]:
        """What each head is actually worth after the statutory limits (old regime only).
        The view passes the employee's latest payslip basic/HRA in the context so the HRA
        exemption can be worked out from declared rent."""
        from .services_income_tax import deduction_breakdown
        breakdown = deduction_breakdown(
            obj.declared_investments, self.context.get('monthly_basic'), self.context.get('monthly_hra'),
        )
        return {head: float(amount) for head, amount in breakdown.items()}

    def get_financial_year(self, obj: EmployeeTaxDeclaration) -> str:
        return f'{obj.financial_year_start}-{str(obj.financial_year_start + 1)[2:]}'

    def get_approved_by_name(self, obj: EmployeeTaxDeclaration) -> str:
        return obj.approved_by.full_name if obj.approved_by_id else ''


class EmployeeTaxDeclarationSaveSerializer(serializers.ModelSerializer):
    """Self-service create/update — only the fields the employee themselves
    controls. Submitting (status='submitted') is a separate explicit action
    (see EmployeeTaxDeclarationSubmitView) rather than a field on this
    serializer, so a plain PATCH can never accidentally lock in a
    declaration."""
    class Meta:
        model  = EmployeeTaxDeclaration
        fields = ['tax_regime', 'declared_investments']

    def validate_declared_investments(self, value):
        try:
            validate_declared_investments(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))
        details = value.get(DETAILS_KEY) or {}
        hra = details.get('hra')
        if hra and hra.get('landlord_pan'):
            hra['landlord_pan'] = str(hra['landlord_pan']).strip().upper()
        loan = details.get('home_loan')
        if loan and loan.get('lender_pan'):
            loan['lender_pan'] = str(loan['lender_pan']).strip().upper()
        return value
