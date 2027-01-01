from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import (
    AuditLog,
    ApprovalWorkflowRule,
    Company,
    Document,
    EmailLog,
    EmailTemplate,
    EmailTemplateAttachment,
    EmailTemplateCategory,
    EmployeeApprovalOverride,
    EmployeeCodeSettings,
    EmployeeDocument,
    EmployeeProfile,
    ExternalAPIKey,
    OTPVerification,
    PasswordResetToken,
    Permission,
    PromotionRecord,
    SMTPSettings,
    User,
)


# ─── Role & Permissions ───────────────────────────────────────────────────────

@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display  = ('codename', 'module', 'action')
    list_filter   = ('module',)
    search_fields = ('codename',)


# ─── User ─────────────────────────────────────────────────────────────────────

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display   = ('email', 'full_name', 'employee_id', 'department', 'branch', 'is_active', 'must_change_password', 'date_joined')
    list_filter    = ('is_active', 'must_change_password', 'is_staff')
    search_fields  = ('email', 'full_name', 'employee_id', 'department', 'branch')
    ordering       = ('email',)
    # The protected details of an employee change only through their own action in the app (name correction, employment change, position
    # change, Login ID change), where the reason, the checks and the audit log are. Here they are shown, also to a superuser.
    readonly_fields = (
        'id', 'date_joined', 'updated_at', 'last_login_ip', 'department', 'designation', 'reporting_manager',
        'email', 'full_name', 'employee_id', 'employee_type', 'branch', 'date_of_joining',
    )

    fieldsets = (
        (None, {'fields': ('id', 'email', 'password')}),
        ('Personal info', {'fields': (
            'full_name', 'employee_id', 'employee_type', 'department', 'designation', 'branch', 'phone', 'date_of_joining')}),
        ('Reporting', {'fields': ('reporting_manager', 'hr')}),
        ('Onboarding', {'fields': ('onboarding_status', 'assessment_status')}),
        ('Security', {'fields': ('must_change_password', 'failed_login_attempts', 'locked_until', 'last_login_ip')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Timestamps', {'fields': ('date_joined', 'updated_at', 'last_login')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'full_name', 'password1', 'password2'),
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        """A new account still needs its e-mail and name."""
        fields = super().get_readonly_fields(request, obj)
        return fields if obj is not None else tuple(field for field in fields if field not in ('email', 'full_name'))

    def save_model(self, request, obj, form, change):
        # Access flags changed here bypass the app's own screens, so the change is written to the audit log with who made it.
        flags = [name for name in ('is_superuser', 'is_staff', 'is_active') if change and name in form.changed_data]
        super().save_model(request, obj, form, change)
        if flags:
            AuditLog.objects.create(
                user=request.user, action='admin_site_user_access_changed', module='accounts', object_id=str(obj.pk),
                changes={name: getattr(obj, name) for name in flags}, ip_address=request.META.get('REMOTE_ADDR'),
            )


# ─── Org Structure ────────────────────────────────────────────────────────────

@admin.register(PromotionRecord)
class PromotionRecordAdmin(admin.ModelAdmin):
    list_display  = ('employee', 'previous_designation', 'new_designation', 'previous_role', 'new_role', 'effective_date', 'promoted_by')
    list_filter   = ('effective_date',)
    search_fields = ('employee__full_name', 'employee__employee_id')
    autocomplete_fields = ('employee', 'promoted_by')


# ─── Auth helpers ─────────────────────────────────────────────────────────────

@admin.register(OTPVerification)
class OTPVerificationAdmin(admin.ModelAdmin):
    list_display  = ('user', 'attempts', 'is_used', 'expires_at', 'created_at')
    list_filter   = ('is_used',)
    readonly_fields = ('created_at',)

    def has_add_permission(self, request):
        return False


@admin.register(PasswordResetToken)
class PasswordResetTokenAdmin(admin.ModelAdmin):
    list_display  = ('user', 'is_used', 'expires_at', 'created_at')
    list_filter   = ('is_used',)
    readonly_fields = ('id', 'created_at')

    def has_add_permission(self, request):
        return False


# ─── External API Keys ───────────────────────────────────────────────────────

@admin.register(ExternalAPIKey)
class ExternalAPIKeyAdmin(admin.ModelAdmin):
    # No raw key value is ever stored — only its hash — so there's nothing
    # to show here beyond metadata; revoking is just flipping is_active,
    # never editing key_hash by hand.
    list_display   = ('name', 'is_active', 'created_by', 'created_at', 'last_used_at')
    list_filter    = ('is_active',)
    readonly_fields = ('id', 'key_hash', 'created_by', 'created_at', 'last_used_at')

    def has_add_permission(self, request):
        # New keys are generated via `manage.py generate_external_api_key`
        # (needs to print the raw key exactly once) — not through this form.
        return False


# ─── Audit ────────────────────────────────────────────────────────────────────

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display  = ('user', 'action', 'module', 'ip_address', 'created_at')
    list_filter   = ('action', 'module')
    search_fields = ('user__email', 'action')
    readonly_fields = ('created_at',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # The audit trail is evidence: nobody removes a row from the admin site, whatever their role.
        return False


# ─── Email Log ────────────────────────────────────────────────────────────────

@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display  = ('recipient_email', 'subject', 'module', 'status', 'is_resend', 'created_at')
    list_filter   = ('status', 'module', 'is_resend', 'has_sensitive_context')
    search_fields = ('recipient_email', 'subject', 'template_name')
    readonly_fields = ('created_at', 'updated_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # What was sent (and what failed) is evidence for support and audit: nobody removes it from the admin site.
        return False


# ─── SMTP ─────────────────────────────────────────────────────────────────────

@admin.register(SMTPSettings)
class SMTPSettingsAdmin(admin.ModelAdmin):
    list_display  = ('name', 'smtp_type', 'host', 'port', 'from_email', 'is_active', 'priority', 'updated_at')
    list_filter   = ('is_active', 'smtp_type', 'priority')
    search_fields = ('name', 'host', 'from_email')
    readonly_fields = ('updated_at', 'updated_by')


# ─── Email Templates ──────────────────────────────────────────────────────────

@admin.register(EmailTemplateCategory)
class EmailTemplateCategoryAdmin(admin.ModelAdmin):
    list_display  = ('display_name', 'name', 'is_builtin', 'order')
    list_filter   = ('is_builtin',)
    search_fields = ('name', 'display_name')


class EmailTemplateAttachmentInline(admin.TabularInline):
    model  = EmailTemplateAttachment
    extra  = 0
    readonly_fields = ('uploaded_at', 'uploaded_by')


@admin.register(EmailTemplate)
class EmailTemplateAdmin(admin.ModelAdmin):
    list_display  = ('display_name', 'name', 'template_type', 'is_active', 'is_builtin', 'updated_at')
    list_filter   = ('is_active', 'is_builtin', 'template_type')
    search_fields = ('name', 'display_name', 'subject')
    readonly_fields = ('updated_at', 'updated_by')
    inlines       = [EmailTemplateAttachmentInline]


# ─── Company & Settings ───────────────────────────────────────────────────────

@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display  = ('company_name', 'jurisdiction', 'pan', 'city', 'state', 'updated_at')
    readonly_fields = ('updated_at', 'updated_by')


@admin.register(EmployeeCodeSettings)
class EmployeeCodeSettingsAdmin(admin.ModelAdmin):
    list_display  = ('prefix', 'padding', 'next_sequence', 'updated_at')
    readonly_fields = ('updated_at', 'updated_by')


# ─── Documents ────────────────────────────────────────────────────────────────

@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display  = ('title', 'category', 'file_type', 'branch', 'uploaded_by', 'is_active', 'uploaded_at')
    list_filter   = ('category', 'file_type', 'is_active', 'branch')
    search_fields = ('title',)
    readonly_fields = ('uploaded_at', 'updated_at', 'uploaded_by')


# ─── Employee Profile & Documents ─────────────────────────────────────────────

@admin.register(EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display  = ('user', 'date_of_birth', 'gender', 'blood_group', 'bank_name', 'birthday_wish_sent_year')
    search_fields = ('user__email', 'user__full_name', 'user__employee_id')
    list_filter   = ('gender', 'marital_status', 'blood_group')
    # Bank details drive the salary transfer. They change only through the employee record, where a change is reviewed and written to
    # the audit log, never through the admin site. The person's own details are corrected in the app as well.
    readonly_fields = (
        'created_at', 'updated_at', 'user', 'middle_name', 'display_name', 'personal_email',
        'account_holder_name', 'account_number', 'ifsc_code', 'bank_name',
    )

    def has_add_permission(self, request) -> bool:
        return False   # the app creates the profile together with the employee


@admin.register(EmployeeDocument)
class EmployeeDocumentAdmin(admin.ModelAdmin):
    list_display  = ('user', 'document_type', 'file_name', 'uploaded_at')
    list_filter   = ('document_type',)
    search_fields = ('user__email', 'user__employee_id')
    readonly_fields = ('uploaded_at', 'updated_at')


# ─── Approval Workflow ────────────────────────────────────────────────────────

@admin.register(ApprovalWorkflowRule)
class ApprovalWorkflowRuleAdmin(admin.ModelAdmin):
    list_display  = ('workflow_type', 'l1_approver_kind', 'l2_approver_kind', 'updated_at')
    readonly_fields = ('updated_at', 'updated_by')


@admin.register(EmployeeApprovalOverride)
class EmployeeApprovalOverrideAdmin(admin.ModelAdmin):
    list_display  = ('employee', 'workflow_type', 'l1_override', 'l2_override', 'updated_at')
    list_filter   = ('workflow_type',)
    search_fields = ('employee__email', 'employee__employee_id')
    readonly_fields = ('updated_at', 'updated_by')
