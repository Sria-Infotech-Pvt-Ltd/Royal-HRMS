from __future__ import annotations

import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password as _check_hash
from django.contrib.auth.hashers import make_password as _make_hash
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import connection, models, transaction
from django.db.models import F
from django.db.models.functions import Lower
from django.utils import timezone

from core.encrypted_fields import EncryptedCharField, blind_index
from core.storage import (
    AuthenticatedRawMediaCloudinaryStorage,
    company_logo_upload_path,
    document_center_upload_path,
    email_template_attachment_upload_path,
    id_card_upload_path,
    profile_photo_upload_path,
)


# ─── Role & Permission ────────────────────────────────────────────────────────

class Role(models.Model):
    name             = models.CharField(max_length=50, unique=True)
    display_name     = models.CharField(max_length=100)
    is_active        = models.BooleanField(default=True)
    can_manage_team  = models.BooleanField(
        default=False,
        help_text='Users with this role appear in manager dropdowns and can manage a team.',
    )
    can_manage_branch = models.BooleanField(
        default=False,
        help_text=(
            'Users with this role have unconditional access to every employee, '
            'request, and record within their own branch — not limited to '
            'employees specifically assigned to them (unlike HR) or their direct '
            'reports (unlike a manager). Scoped to one branch, unlike settings.edit '
            'which is org-wide.'
        ),
    )
    is_system_role = models.BooleanField(
        default=False,
        help_text=(
            'One of the roles this company was provisioned with (System Admin, '
            'Branch Admin, HR, Manager, Employee) — cannot be deleted, regardless '
            'of name. Permissions and the display name stay fully editable; only '
            'deletion is blocked, so the rest of the app can always assume these '
            'roles exist.'
        ),
    )
    created_at   = models.DateTimeField(auto_now_add=True, null=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_roles'

    def __str__(self) -> str:
        return self.display_name


class Permission(models.Model):
    module   = models.CharField(max_length=50)
    action   = models.CharField(max_length=20)
    codename = models.CharField(max_length=100, unique=True)

    class Meta:
        db_table = 'hrms_permissions'
        ordering = ['module', 'action']
        indexes = [
            models.Index(fields=['module', 'action'], name='permission_module_action_idx'),
        ]

    def __str__(self) -> str:
        return self.codename


class RolePermission(models.Model):
    role       = models.ForeignKey(Role,       on_delete=models.CASCADE, related_name='role_permissions')
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE, related_name='role_permissions')
    granted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table      = 'hrms_role_permissions'
        unique_together = ('role', 'permission')

    def __str__(self) -> str:
        return f'{self.role.name} → {self.permission.codename}'


# ─── User ─────────────────────────────────────────────────────────────────────

class UserManager(BaseUserManager):
    def create_user(self, email: str, password: str | None = None, **extra_fields) -> User:
        if not email:
            raise ValueError('Email address is required')
        email = self.normalize_email(email)
        user  = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra_fields) -> User:
        extra_fields.setdefault('is_staff',           True)
        extra_fields.setdefault('is_superuser',       True)
        extra_fields.setdefault('must_change_password', False)
        if not extra_fields.get('is_staff'):
            raise ValueError('Superuser must have is_staff=True.')
        if not extra_fields.get('is_superuser'):
            raise ValueError('Superuser must have is_superuser=True.')
        if 'role' not in extra_fields:
            try:
                extra_fields['role'] = Role.objects.get(name='system_admin')
            except Role.DoesNotExist:
                pass
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):

    ONBOARDING_PENDING   = 'pending'
    ONBOARDING_DRAFT     = 'draft'
    ONBOARDING_SUBMITTED = 'submitted'
    ONBOARDING_COMPLETE  = 'complete'
    ONBOARDING_REJECTED  = 'rejected'
    ONBOARDING_CHOICES   = [
        (ONBOARDING_PENDING,   'Pending'),
        (ONBOARDING_DRAFT,     'In Progress'),
        (ONBOARDING_SUBMITTED, 'Submitted — awaiting approval'),
        (ONBOARDING_COMPLETE,  'Complete'),
        (ONBOARDING_REJECTED,  'Needs Revision'),
    ]

    ASSESSMENT_PENDING  = 'pending'
    ASSESSMENT_COMPLETE = 'complete'
    ASSESSMENT_CHOICES  = [
        (ASSESSMENT_PENDING,  'Pending'),
        (ASSESSMENT_COMPLETE, 'Complete'),
    ]

    # Profile photo — a plain displayable image (shown in the sidebar, header,
    # and Profile page), unrelated to apps.attendance's face-ID verification
    # feature which stores a numeric face descriptor, never an image.
    PROFILE_PHOTO_ALLOWED_MIME_TYPES = {'image/jpeg', 'image/png'}
    PROFILE_PHOTO_MIN_SIZE           = 100 * 1024   # 100 KB
    PROFILE_PHOTO_MAX_SIZE           = 200 * 1024   # 200 KB

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email       = models.EmailField(unique=True)
    full_name   = models.CharField(max_length=150)
    role        = models.ForeignKey(
                      Role,
                      on_delete=models.SET_NULL,
                      null=True,
                      blank=True,
                      related_name='users',
                  )
    employee_id     = models.CharField(max_length=20, blank=True, db_index=True)
    department      = models.CharField(max_length=100, blank=True)
    designation     = models.CharField(max_length=100, blank=True)
    branch          = models.CharField(max_length=100, blank=True)
    phone           = models.CharField(max_length=20, blank=True)
    date_of_joining = models.DateField(null=True, blank=True)
    # Notice period HR assigned to this employee, in calendar days (empty = not
    # assigned). A resignation uses it for the expected last working day.
    notice_period_days = models.PositiveSmallIntegerField(null=True, blank=True)
    # Employee Type chosen at Add Employee / bulk import and editable on the Employee
    # Profile (blank = not recorded). A label only; Full-time / Part-time is the
    # effective-dated EmploymentTypeChange below.
    EMPLOYEE_TYPE_CHOICES = [
        ('Permanent', 'Permanent'), ('Contract', 'Contract'),
        ('Intern', 'Intern'), ('Probation', 'Probation'),
    ]
    employee_type = models.CharField(max_length=20, choices=EMPLOYEE_TYPE_CHOICES, blank=True, default='')
    reporting_manager = models.ForeignKey(
                            'self',
                            on_delete=models.SET_NULL,
                            null=True,
                            blank=True,
                            related_name='direct_reports',
                        )
    hr = models.ForeignKey(
             'self',
             on_delete=models.SET_NULL,
             null=True,
             blank=True,
             related_name='hr_employees',
         )
    # Manager-role users have no reporting_manager (they ARE the manager for
    # others — see _auto_assign_managers) and HR-role users often auto-assign
    # to their branch's manager but may end up with none either. This gives
    # Manager/HR profiles a designated approver for their own requests (e.g.
    # separation) instead of leaving that stage permanently unreachable.
    reporting_approver = models.ForeignKey(
                              'self',
                              on_delete=models.SET_NULL,
                              null=True,
                              blank=True,
                              related_name='approver_for',
                          )
    is_active       = models.BooleanField(default=True)
    # Employment separation (apps/hrms/services_separation.py). employment_end_date is
    # the effective last working day of an approved separation; separation_status
    # tells a separated employee apart from one HR deactivated by hand (both are
    # is_active=False). tokens_valid_after: tokens issued before it are refused,
    # so an old session never comes back if the account is reactivated.
    SEPARATION_NONE      = ''
    SEPARATION_NOTICE    = 'notice'
    SEPARATION_SEPARATED = 'separated'
    SEPARATION_STATUS_CHOICES = [
        (SEPARATION_NONE, 'Not separating'),
        (SEPARATION_NOTICE, 'Serving notice'),
        (SEPARATION_SEPARATED, 'Separated'),
    ]
    employment_end_date = models.DateField(null=True, blank=True)
    separation_status   = models.CharField(max_length=12, choices=SEPARATION_STATUS_CHOICES, blank=True, default='')
    separated_at        = models.DateTimeField(null=True, blank=True)
    tokens_valid_after  = models.DateTimeField(null=True, blank=True)
    is_staff      = models.BooleanField(default=False)
    must_change_password    = models.BooleanField(default=True)
    onboarding_status       = models.CharField(
                                  max_length=20,
                                  choices=ONBOARDING_CHOICES,
                                  default=ONBOARDING_PENDING,
                              )
    assessment_status       = models.CharField(
                                  max_length=20,
                                  choices=ASSESSMENT_CHOICES,
                                  default=ASSESSMENT_PENDING,
                              )
    failed_login_attempts   = models.PositiveSmallIntegerField(default=0)
    locked_until            = models.DateTimeField(null=True, blank=True)
    last_login_ip           = models.GenericIPAddressField(null=True, blank=True)
    profile_photo           = models.ImageField(upload_to=profile_photo_upload_path, null=True, blank=True)
    date_joined  = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    USERNAME_FIELD  = 'email'
    REQUIRED_FIELDS = ['full_name']

    objects = UserManager()

    class Meta:
        db_table = 'hrms_users'
        indexes = [
            models.Index(fields=['role', 'is_active'],  name='user_role_active_idx'),
            models.Index(fields=['department'],          name='user_department_idx'),
            models.Index(fields=['designation'],         name='user_designation_idx'),
            # Phase 4: `branch` is a plain CharField with no index at all today,
            # despite being filtered repeatedly (payroll cycle scoping, branch
            # admin screens, dashboard counts) — matches the existing
            # (role, is_active) precedent above.
            models.Index(fields=['branch', 'is_active'], name='user_branch_active_idx'),
            # Phase 4: onboarding_status is filtered alongside is_active in
            # several dashboard aggregate-count queries (onboarding funnel
            # widgets) with no supporting index today.
            models.Index(fields=['onboarding_status', 'is_active'], name='user_onboard_active_idx'),
        ]

    def __str__(self) -> str:
        return self.email

    # ── Lockout helpers ───────────────────────────────────────────────────────

    def is_locked(self) -> bool:
        """Return True if the account is currently locked out."""
        if not self.locked_until:
            return False
        if timezone.now() < self.locked_until:
            return True
        # Lock has expired — clear it atomically (fire-and-forget; failure is harmless)
        User.objects.filter(pk=self.pk, locked_until=self.locked_until).update(
            locked_until=None,
            failed_login_attempts=0,
        )
        self.locked_until           = None
        self.failed_login_attempts  = 0
        return False

    @transaction.atomic
    def increment_failed_login(self) -> None:

        max_attempts    = getattr(settings, 'LOGIN_MAX_ATTEMPTS', 5)
        lockout_minutes = getattr(settings, 'LOGIN_LOCKOUT_MINUTES', 30)

        # Atomic increment — safe under concurrent requests
        User.objects.filter(pk=self.pk).update(
            failed_login_attempts=F('failed_login_attempts') + 1
        )
        self.refresh_from_db(fields=['failed_login_attempts'])

        if self.failed_login_attempts >= max_attempts:
            lock_until = timezone.now() + timedelta(minutes=lockout_minutes)
            User.objects.filter(pk=self.pk).update(locked_until=lock_until)
            self.locked_until = lock_until

    def reset_failed_login(self, ip_address: str | None = None) -> None:
        """Reset lockout state on successful login."""
        update_fields = {
            'failed_login_attempts': 0,
            'locked_until': None,
        }
        if ip_address:
            update_fields['last_login_ip'] = ip_address
        User.objects.filter(pk=self.pk).update(**update_fields)
        self.failed_login_attempts  = 0
        self.locked_until           = None
        if ip_address:
            self.last_login_ip = ip_address


# ─── Organisation Structure ───────────────────────────────────────────────────

class Department(models.Model):
    name        = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=300, blank=True)
    manager     = models.ForeignKey(
                      'User',
                      on_delete=models.SET_NULL,
                      null=True, blank=True,
                      related_name='managed_departments',
                  )
    is_active   = models.BooleanField(default=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_departments'
        ordering = ['name']

    def __str__(self) -> str:
        return self.name


class Designation(models.Model):
    name        = models.CharField(max_length=100)
    department  = models.ForeignKey(
                      Department, on_delete=models.CASCADE, related_name='designations'
                  )
    level       = models.PositiveIntegerField(
        default=0,
        help_text=(
            'Seniority level used to validate promotions (higher = more senior). '
            '0 means "not yet configured" — promotion hierarchy validation is '
            'skipped for a designation until it is given a real level > 0.'
        ),
    )
    is_active   = models.BooleanField(default=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table        = 'hrms_designations'
        unique_together = ('name', 'department')
        ordering        = ['name']

    def __str__(self) -> str:
        return f'{self.name} ({self.department.name})'


class PromotionRecord(models.Model):
    """Immutable audit trail of designation/role changes made through
    EmployeeDetailView.put(). One row per PUT call that actually changed
    designation and/or role — never updated or deleted after creation.

    Designation/role are snapshotted as plain strings (matching
    User.designation, a bare CharField with no FK) rather than FKs, so a
    later rename/deletion of a Designation/Role never rewrites history.
    """
    employee = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='promotion_records',
    )
    previous_designation = models.CharField(max_length=100, blank=True)
    new_designation = models.CharField(max_length=100, blank=True)
    previous_role = models.CharField(max_length=50, blank=True)
    new_role = models.CharField(max_length=50, blank=True)
    effective_date = models.DateField()
    remarks = models.TextField(blank=True, default='')
    promoted_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='promotions_made',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_promotion_records'
        ordering = ['-effective_date', '-created_at']
        indexes = [
            models.Index(fields=['employee', '-effective_date'], name='promo_employee_effdate_idx'),
        ]

    def __str__(self) -> str:
        return f'{self.employee.full_name}: {self.previous_designation} -> {self.new_designation} ({self.effective_date})'


# ─── OTP Verification ─────────────────────────────────────────────────────────

class OTPVerification(models.Model):
    
    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name='otps')
    otp        = models.CharField(max_length=128)   # stores the hash, not the plain OTP
    attempts   = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    is_used    = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = 'otp_verifications'
        ordering = ['-created_at']
        indexes  = [
            models.Index(fields=['user', 'is_used', 'expires_at']),
        ]

    def __str__(self) -> str:
        return f'OTP for {self.user.email} (used={self.is_used})'

    def is_valid(self) -> bool:
        max_attempts = getattr(settings, 'OTP_MAX_ATTEMPTS', 5)
        return (
            not self.is_used
            and self.attempts <= max_attempts
            and timezone.now() < self.expires_at
        )

    def check_otp(self, plain_otp: str) -> bool:
        """Verify a plain OTP against the stored hash."""
        return _check_hash(plain_otp, self.otp)

    @classmethod
    @transaction.atomic
    def create_for_user(cls, user: User) -> tuple[OTPVerification, str]:
       
        from apps.accounts.utils import generate_otp  # avoid circular import

        cls.objects.filter(user=user, is_used=False).update(is_used=True)

        expiry_minutes = getattr(settings, 'OTP_EXPIRY_MINUTES', 10)
        plain_otp      = generate_otp()

        otp_obj = cls.objects.create(
            user       = user,
            otp        = _make_hash(plain_otp),   # store the hash
            expires_at = timezone.now() + timedelta(minutes=expiry_minutes),
        )
        return otp_obj, plain_otp


# ─── Password Reset Token ──────────────────────────────────────────────────────

class PasswordResetToken(models.Model):
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reset_tokens')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    is_used    = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = 'hrms_password_reset_tokens'

    def __str__(self) -> str:
        return f'ResetToken({self.user.email}, used={self.is_used})'

    def is_valid(self) -> bool:
        return not self.is_used and timezone.now() < self.expires_at

    @classmethod
    @transaction.atomic
    def create_for_user(cls, user: User) -> PasswordResetToken:
        """Invalidate all outstanding tokens for this user then issue a new one."""
        cls.objects.filter(user=user, is_used=False).update(is_used=True)
        return cls.objects.create(
            user       = user,
            expires_at = timezone.now() + timedelta(minutes=60),
        )


# ─── Audit Log ────────────────────────────────────────────────────────────────

class AuditLog(models.Model):
    """Immutable append-only audit trail. User FK is SET_NULL so logs survive user deletion."""
    user       = models.ForeignKey(
                     User, on_delete=models.SET_NULL, null=True, blank=True,
                     related_name='audit_logs',
                 )
    action     = models.CharField(max_length=100)
    module     = models.CharField(max_length=50)
    object_id  = models.CharField(max_length=100, blank=True)
    changes    = models.JSONField(default=dict)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # The branch this event pertains to (the affected employee/candidate/
    # document/cycle's branch) — NOT necessarily the acting user's own
    # branch, e.g. a system_admin editing a Mumbai employee. Falls back to
    # the actor's branch at call sites that haven't been updated to pass an
    # explicit target branch, and for actions with no meaningful target
    # (login/logout, settings, role management). Plain branch-name string,
    # matching User.branch's convention, so it can be compared directly
    # against request.user.branch for HR's branch-scoped audit view.
    branch     = models.CharField(max_length=100, null=True, blank=True, default='')

    class Meta:
        db_table = 'hrms_audit_logs'
        ordering = ['-created_at']
        indexes = [
            # Phase 4: AuditLogListView / SystemAdminAuditLogsView both filter
            # by module combined with a created_at date-range, on an
            # ever-growing, unbounded table — the standalone created_at index
            # alone can't serve the module-scoped queries efficiently.
            models.Index(fields=['module', 'created_at'], name='auditlog_module_created_idx'),
            # apps.voice_commands.audit._check_anomaly filters by user first
            # (then module/action as cheap post-filters within an already
            # per-user, time-windowed row set) — the index above leads with
            # module instead, so it can't serve this query. Runs on every
            # permission-denied/no-match voice event.
            models.Index(fields=['user', 'created_at'], name='auditlog_user_created_idx'),
        ]

    def __str__(self) -> str:
        actor = self.user.email if self.user_id else 'system'
        return f'[{self.module}] {self.action} by {actor}'


# ─── SMTP Settings ────────────────────────────────────────────────────────────

class SMTPSettings(models.Model):

    class SMTPType(models.TextChoices):
        LOCAL  = 'local',  'Local (Gmail / Custom SMTP)'
        SERVER = 'server', 'Server (Dedicated Mail Server)'

    class Provider(models.TextChoices):
        """
        UI-only convenience label layered on top of the existing generic
        host/port/username/password/use_tls fields — every provider here
        sends over plain SMTP, so nothing about the send path (_get_smtp_
        connection, send_template_email, etc.) needs to know or care which
        of these a row was created from. Blank ('') covers every row that
        existed before this field was added — deliberately NOT backfilled
        to any specific choice, so a pre-existing config is simply treated
        as "unspecified/custom", matching its prior (provider-less) behavior
        exactly.
        """
        GMAIL      = 'gmail',            'Gmail'
        AMAZON_SES = 'amazon_ses',       'Amazon SES'
        ZOHO       = 'zoho_mail',        'Zoho Mail'
        BREVO      = 'brevo',            'Brevo (Sendinblue)'
        RESEND     = 'resend',           'Resend'
        OUTLOOK365 = 'outlook365',       'Outlook / Office 365'
        CUSTOM     = 'custom_smtp',      'Custom SMTP'
        DEDICATED  = 'dedicated_server', 'Dedicated Mail Server'

    class Priority(models.TextChoices):
        NORMAL = 'normal', 'Normal'
        HIGH   = 'high',   'High'
        LOW    = 'low',    'Low'

    class ReceiverEmailType(models.TextChoices):
        EMAIL_ID          = 'email_id',          'Email ID'
        PERSONAL_EMAIL_ID = 'personal_email_id', 'Personal Email ID'

    name                = models.CharField(max_length=100, unique=True)
    smtp_type           = models.CharField(
                              max_length=10,
                              choices=SMTPType.choices,
                              default=SMTPType.LOCAL,
                          )
    provider            = models.CharField(
                              max_length=20,
                              choices=Provider.choices,
                              blank=True,
                              default='',
                          )
    host                = models.CharField(max_length=255)
    port                = models.PositiveIntegerField(default=587)
    username            = models.CharField(max_length=255)   # may be email OR plain username
    password            = models.CharField(max_length=255)
    use_tls             = models.BooleanField(default=True)
    sender_name         = models.CharField(max_length=255, blank=True)
    from_email          = models.EmailField(max_length=255)
    bcc_email           = models.EmailField(max_length=255, blank=True)
    priority            = models.CharField(
                              max_length=10, choices=Priority.choices, default=Priority.NORMAL
                          )
    receiver_email_type = models.CharField(
                              max_length=20,
                              choices=ReceiverEmailType.choices,
                              default=ReceiverEmailType.EMAIL_ID,
                          )
    is_active           = models.BooleanField(default=False)
    updated_at          = models.DateTimeField(auto_now=True)
    updated_by          = models.ForeignKey(
                              User, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='smtp_updates',
                          )

    class Meta:
        db_table         = 'hrms_smtp_settings'
        verbose_name     = 'SMTP Settings'
        verbose_name_plural = 'SMTP Settings'

    def __str__(self) -> str:
        status = 'active' if self.is_active else 'inactive'
        return f'{self.name} — {status}'

    @classmethod
    def get_active(cls) -> SMTPSettings | None:
        return cls.objects.filter(is_active=True).first()

    @transaction.atomic
    def activate(self) -> None:
        """Activate this config and deactivate the other — atomically."""
        SMTPSettings.objects.exclude(pk=self.pk).update(is_active=False)
        SMTPSettings.objects.filter(pk=self.pk).update(is_active=True)
        self.is_active = True


# ─── Email Templates ──────────────────────────────────────────────────────────

class EmailTemplateCategory(models.Model):
    name         = models.CharField(max_length=50, unique=True)
    display_name = models.CharField(max_length=100)
    is_builtin   = models.BooleanField(default=False)
    order        = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = 'hrms_email_template_categories'
        ordering = ['order', 'display_name']

    def __str__(self) -> str:
        return self.display_name


class EmailTemplate(models.Model):

    name                = models.CharField(max_length=100, unique=True)
    display_name        = models.CharField(max_length=200)
    description         = models.CharField(max_length=500, blank=True)
    template_type       = models.CharField(max_length=50, default='notification')
    subject             = models.CharField(max_length=500)
    body                = models.TextField()
    is_active           = models.BooleanField(default=True)
    is_builtin          = models.BooleanField(default=False)
    available_variables = models.JSONField(
                              default=list,
                              help_text='List of {VARIABLE} names supported by this template.',
                          )
    updated_at          = models.DateTimeField(auto_now=True)
    updated_by          = models.ForeignKey(
                              User,
                              on_delete=models.SET_NULL,
                              null=True,
                              blank=True,
                              related_name='email_template_updates',
                          )

    class Meta:
        db_table = 'hrms_email_templates'
        ordering = ['template_type', 'display_name']

    def __str__(self) -> str:
        return self.display_name

    def render(self, context: dict) -> tuple[str, str]:
        subject = self.subject
        body    = self.body
        for key, value in context.items():
            # Strip CR/LF to prevent SMTP header injection via subject line
            safe_value  = str(value).replace('\r', '').replace('\n', ' ')
            placeholder = '{' + key + '}'
            subject     = subject.replace(placeholder, safe_value)
            body        = body.replace(placeholder, safe_value)
        return subject, body


# ─── Company (singleton) ──────────────────────────────────────────────────────

class Company(models.Model):
    """Single legal entity. Only one record ever exists in this table."""

    MONTH_CHOICES = [
        ('January',   'January'),   ('February', 'February'), ('March',    'March'),
        ('April',     'April'),     ('May',       'May'),      ('June',     'June'),
        ('July',      'July'),      ('August',    'August'),   ('September','September'),
        ('October',   'October'),   ('November',  'November'), ('December', 'December'),
    ]

    company_name   = models.CharField(max_length=200)
    trade_name     = models.CharField(max_length=200, blank=True)
    logo           = models.ImageField(upload_to=company_logo_upload_path, null=True, blank=True)
    gstin          = models.CharField(max_length=15)
    cin            = models.CharField(max_length=21)
    pan            = models.CharField(max_length=10)
    tan            = models.CharField(max_length=10)
    address        = models.TextField(max_length=500)
    city           = models.CharField(max_length=100)
    state          = models.CharField(max_length=100)
    pin_code       = models.CharField(max_length=6)
    website        = models.CharField(max_length=255, blank=True)
    official_phone = models.CharField(max_length=15, blank=True)
    portal_url     = models.CharField(
                         max_length=255, blank=True,
                         help_text='Employee onboarding portal URL sent in invitation emails.',
                     )
    financial_year_start_month = models.CharField(
                         max_length=10,
                         choices=MONTH_CHOICES,
                         default='April',
                         help_text='First month of the financial year (e.g. "April" for Apr–Mar).',
                     )
    updated_at     = models.DateTimeField(auto_now=True)
    updated_by     = models.ForeignKey(
                         User,
                         on_delete=models.SET_NULL,
                         null=True,
                         blank=True,
                         related_name='company_updates',
                     )

    class Meta:
        db_table = 'hrms_company'

    def __str__(self) -> str:
        return self.company_name


# ─── Employee Code Settings (singleton) ──────────────────────────────────────


class EmployeeCodeSettings(models.Model):
    """Singleton row (pk=1) that governs how employee IDs are generated."""
    # Where the date of joining sits relative to the name initials. Per
    # company (this row lives in each tenant schema); the default is the
    # original format, so companies that never choose keep it unchanged.
    FORMAT_DATE_INITIALS   = 'date_initials'    # prefix + DDMM + first + last initial → RSS0308TG
    FORMAT_FIRST_DATE_LAST = 'first_date_last'  # prefix + first initial + DDMM + last initial → RIST0308G
    FORMAT_CHOICES = [
        (FORMAT_DATE_INITIALS,   'Prefix + DDMM + initials (e.g. RSS0308TG)'),
        (FORMAT_FIRST_DATE_LAST, 'Prefix + first initial + DDMM + last initial (e.g. RIST0308G)'),
    ]

    prefix        = models.CharField(max_length=10, default='EMP')
    id_format     = models.CharField(max_length=20, choices=FORMAT_CHOICES, default=FORMAT_DATE_INITIALS)
    padding       = models.PositiveSmallIntegerField(default=5)
    next_sequence = models.PositiveIntegerField(default=1)
    updated_at    = models.DateTimeField(auto_now=True)
    updated_by    = models.ForeignKey(
                        User,
                        on_delete=models.SET_NULL,
                        null=True,
                        blank=True,
                        related_name='employee_code_updates',
                    )

    class Meta:
        db_table = 'hrms_employee_code_settings'

    def __str__(self) -> str:
        return f'{self.prefix} ({self.get_id_format_display()})'

    @classmethod
    def get(cls) -> 'EmployeeCodeSettings':
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={'prefix': 'EMP', 'padding': 5, 'next_sequence': 1},
        )
        return obj

    @classmethod
    def _initials(cls, first_name: str, last_name: str) -> str:
        """First letter of the first word + first letter of the LAST word of
        the whole name, uppercased — middle names are ignored, so
        'Mary Jane Smith' is MS however it was split into first/last
        (form fields, or onboarding's full_name.split(' ', 1)).

        Single-word name (e.g. a Branch Admin quick-add, or a one-word
        onboarding full_name) repeats the one initial instead of a filler
        letter, so a real person's ID never contains a character that
        didn't come from their own name. Blank name (fully degenerate data)
        falls back to 'XX' so this never returns a blank or
        single-character segment.
        """
        words = f'{first_name or ""} {last_name or ""}'.split()
        if not words:
            return 'XX'
        return f'{words[0][:1].upper()}{words[-1][:1].upper()}'

    @classmethod
    def build_base_id(cls, prefix: str, id_format: str, first_name: str, last_name: str, doj) -> str:
        """The id before any collision suffix — shared by new-employee
        generation and the convert_employee_ids command so the two can't drift."""
        ddmm = doj.strftime('%d%m')
        initials = cls._initials(first_name, last_name)
        if id_format == cls.FORMAT_FIRST_DATE_LAST:
            return f'{prefix}{initials[0]}{ddmm}{initials[1]}'
        return f'{prefix}{ddmm}{initials}'

    @classmethod
    def generate_employee_id(
        cls,
        first_name: str,
        last_name: str,
        date_of_joining=None,
    ) -> str:
        """Generate ID from prefix, date of joining (DDMM) and name initials,
        in the company's id_format (see build_base_id).

        Format examples for Teerdaveni Gedela joining 3 Aug:
        date_initials → RSS0308TG; first_date_last → RIST0308G

        Two different employees can legitimately share DDMM+initials (e.g.
        two "RK"s joining the same day) — collisions are resolved by
        appending 2, 3, 4... to the base id until a free one is found,
        inside the same select_for_update()-protected critical section
        every caller already goes through, so two concurrent requests can
        never claim the same id (the second blocks until the first's
        check-and-decide finishes, same as the previous sequence-counter
        design relied on for its own atomicity).

        next_sequence is intentionally no longer consumed here — the new
        format doesn't need a running counter — and is left untouched
        rather than incremented for a value nothing reads anymore.
        """
        from datetime import date as _date
        from datetime import datetime as _datetime

        from django.db import transaction as _tx

        doj = date_of_joining or _date.today()
        if isinstance(doj, str):
            doj = _datetime.strptime(doj, '%Y-%m-%d').date()

        with _tx.atomic():
            cfg = cls.objects.select_for_update().get_or_create(
                pk=1,
                defaults={'prefix': 'EMP', 'padding': 5, 'next_sequence': 1},
            )[0]
            prefix = cfg.prefix or 'EMP'
            base   = cls.build_base_id(prefix, cfg.id_format, first_name, last_name, doj)

            candidate = base
            suffix = 2
            while User.objects.filter(employee_id=candidate).exists():
                candidate = f'{base}{suffix}'
                suffix += 1

        return candidate


# ─── ID Card Settings (singleton) ────────────────────────────────────────────

class IdCardSettings(models.Model):
    """
    Singleton row (pk=1) for Settings → ID Card.

    The uploaded PDF is kept only as the approved design reference — a
    flattened design export can't be filled in with another employee's
    data, so cards are rendered from the built-in HTML/CSS template. The
    company logo and website come from Company; nothing is duplicated here.
    """
    DEFAULT_SIGNATORY_LABEL = 'Authorised Signatory'

    reference_pdf      = models.FileField(
                             upload_to=id_card_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage(),
                             null=True, blank=True,
                         )
    reference_pdf_name = models.CharField(max_length=255, blank=True)
    reference_pdf_size = models.PositiveIntegerField(null=True, blank=True, help_text='File size in bytes')
    signature_image    = models.FileField(
                             upload_to=id_card_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage(),
                             null=True, blank=True,
                         )
    signatory_label    = models.CharField(max_length=60, default=DEFAULT_SIGNATORY_LABEL)
    terms              = models.TextField(
                             blank=True,
                             help_text='One condition per line; {company} is replaced with the company name. '
                                       'Blank uses the default conditions.',
                         )
    show_date_of_birth       = models.BooleanField(default=True)
    show_residential_address = models.BooleanField(default=True)
    show_contact_details     = models.BooleanField(default=True)
    updated_at         = models.DateTimeField(auto_now=True)
    updated_by         = models.ForeignKey(
                             User, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='id_card_settings_updates',
                         )

    class Meta:
        db_table = 'hrms_id_card_settings'

    def __str__(self) -> str:
        return 'ID card settings'

    @classmethod
    def get(cls) -> 'IdCardSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ─── Birthday Settings (singleton) ───────────────────────────────────────────

class BirthdaySettings(models.Model):
    """Singleton row (pk=1) that governs the automatic birthday wishes feature.

    The birthday email's subject/body is intentionally NOT duplicated here —
    it's already admin-editable via the 'birthday_wish' EmailTemplate row
    (Settings → Email Templates). This model only covers what that page
    doesn't: the master on/off switch and the dashboard/notification copy.
    """
    is_enabled = models.BooleanField(default=True)
    banner_message_template = models.TextField(
        default='We wish you a wonderful year filled with happiness, good '
                'health, success, and prosperity. Have an amazing birthday! 🎂',
    )
    employee_notification_template = models.TextField(
        default='We wish you a wonderful birthday and a successful year ahead.',
    )
    team_notification_template = models.TextField(
        default="Today is {employee_name}'s birthday. Take a moment to wish "
                'your teammate a wonderful birthday.',
    )
    manager_notification_template = models.TextField(
        default="Today is {employee_name}'s birthday. Your team member is "
                'celebrating their birthday today.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='birthday_settings_updates',
    )

    class Meta:
        db_table = 'hrms_birthday_settings'

    def __str__(self) -> str:
        return 'Birthday Settings (enabled)' if self.is_enabled else 'Birthday Settings (disabled)'

    @classmethod
    def get(cls) -> 'BirthdaySettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ─── Document Center ──────────────────────────────────────────────────────────

class Document(models.Model):
    CATEGORY_POLICY   = 'policy'
    CATEGORY_FORM     = 'form'
    CATEGORY_TEMPLATE = 'template'
    CATEGORY_OTHER    = 'other'
    CATEGORY_CHOICES  = [
        (CATEGORY_POLICY,   'Policy'),
        (CATEGORY_FORM,     'Form'),
        (CATEGORY_TEMPLATE, 'Template'),
        (CATEGORY_OTHER,    'Other'),
    ]

    MIME_TO_TYPE = {
        'application/pdf':                                                            'PDF',
        'application/msword':                                                         'DOC',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document':   'DOCX',
        'application/vnd.ms-excel':                                                   'XLS',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':         'XLSX',
        'application/vnd.ms-powerpoint':                                              'PPT',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'PPTX',
        'image/jpeg': 'JPG',
        'image/png':  'PNG',
        'text/plain': 'TXT',
        'text/csv':   'CSV',
    }
    ALLOWED_MIME_TYPES = set(MIME_TO_TYPE.keys())
    MAX_FILE_SIZE      = 25 * 1024 * 1024   # 25 MB

    title       = models.CharField(max_length=200)
    description = models.TextField(blank=True, default='')
    category    = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_OTHER)
    file        = models.FileField(upload_to=document_center_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage())
    file_name   = models.CharField(max_length=255)
    file_type   = models.CharField(max_length=10)       # PDF / DOCX / XLSX …
    file_size   = models.PositiveBigIntegerField()       # bytes
    branch      = models.ForeignKey(
                      'branch.Branch',
                      on_delete=models.SET_NULL,
                      null=True, blank=True,
                      related_name='documents',
                  )
    uploaded_by = models.ForeignKey(
                      User,
                      on_delete=models.SET_NULL,
                      null=True,
                      related_name='uploaded_documents',
                  )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)
    is_active   = models.BooleanField(default=True)
    # Employees must acknowledge and accept this document (e.g. Company
    # Policy). version goes up whenever the file is replaced, so everyone has
    # to acknowledge the new version again.
    requires_acknowledgement = models.BooleanField(default=False)
    version     = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = 'hrms_documents'
        ordering = ['-uploaded_at']
        indexes  = [
            models.Index(fields=['category'],    name='doc_category_idx'),
            models.Index(fields=['branch'],      name='doc_branch_idx'),
            models.Index(fields=['uploaded_at'], name='doc_uploaded_at_idx'),
        ]

    def __str__(self) -> str:
        return self.title


class DocumentAcknowledgement(models.Model):
    """An employee's own acknowledgement and acceptance of one version of a
    Document. Only ever created by that employee — never on their behalf."""

    document        = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='acknowledgements')
    employee        = models.ForeignKey(User, on_delete=models.CASCADE, related_name='document_acknowledgements')
    version         = models.PositiveIntegerField()
    acknowledged_at = models.DateTimeField(auto_now_add=True)
    ip_address      = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = 'hrms_document_acknowledgements'
        ordering = ['-acknowledged_at']
        constraints = [
            models.UniqueConstraint(fields=['document', 'employee', 'version'], name='doc_ack_unique_version'),
        ]

    def __str__(self) -> str:
        return f'{self.employee_id} acknowledged {self.document_id} v{self.version}'


class CompanyContact(models.Model):
    """One row of the Company Contact Matrix — who to contact (and in what
    order) for HR matters. Entered by HR; nothing is pre-filled."""

    name             = models.CharField(max_length=150)
    designation      = models.CharField(max_length=150, blank=True, default='')
    department       = models.CharField(max_length=100, blank=True, default='')
    email            = models.EmailField(blank=True, default='')
    phone            = models.CharField(max_length=20, blank=True, default='')
    purpose          = models.CharField(
        max_length=255, blank=True, default='',
        help_text='What to contact them about, e.g. attendance, WFH, leave, payroll.',
    )
    escalation_level = models.PositiveSmallIntegerField(
        default=1, help_text='1 = first point of contact; higher = escalate to.',
    )
    branch           = models.ForeignKey(
        'branch.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='company_contacts',
        help_text='Blank = company-wide.',
    )
    display_order    = models.PositiveSmallIntegerField(default=0)
    is_active        = models.BooleanField(default=True)
    created_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_company_contacts'
        ordering = ['escalation_level', 'display_order', 'name']

    def __str__(self) -> str:
        return self.name


# ─── Employee Profile (onboarding wizard data) ────────────────────────────────

class EmployeeProfile(models.Model):
    GENDER_MALE    = 'male'
    GENDER_FEMALE  = 'female'
    GENDER_OTHER   = 'other'
    GENDER_CHOICES = [
        (GENDER_MALE,   'Male'),
        (GENDER_FEMALE, 'Female'),
        (GENDER_OTHER,  'Other / Prefer not to say'),
    ]

    MARITAL_SINGLE   = 'single'
    MARITAL_MARRIED  = 'married'
    MARITAL_DIVORCED = 'divorced'
    MARITAL_WIDOWED  = 'widowed'
    MARITAL_CHOICES  = [
        (MARITAL_SINGLE,   'Single'),
        (MARITAL_MARRIED,  'Married'),
        (MARITAL_DIVORCED, 'Divorced'),
        (MARITAL_WIDOWED,  'Widowed'),
    ]

    BLOOD_CHOICES = [
        ('A+', 'A+'), ('A-', 'A-'), ('B+', 'B+'), ('B-', 'B-'),
        ('O+', 'O+'), ('O-', 'O-'), ('AB+', 'AB+'), ('AB-', 'AB-'),
    ]

    ACCOUNT_SAVINGS = 'savings'
    ACCOUNT_CURRENT = 'current'
    ACCOUNT_CHOICES = [
        (ACCOUNT_SAVINGS, 'Savings'),
        (ACCOUNT_CURRENT, 'Current'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')

    # Personal
    date_of_birth      = models.DateField(null=True, blank=True)
    gender             = models.CharField(max_length=10, choices=GENDER_CHOICES, blank=True)
    marital_status     = models.CharField(max_length=20, choices=MARITAL_CHOICES, blank=True)
    father_name        = models.CharField(max_length=150, blank=True)
    blood_group        = models.CharField(max_length=5, choices=BLOOD_CHOICES, blank=True)
    current_address    = models.TextField(blank=True)
    permanent_address  = models.TextField(blank=True)

    # Education
    highest_qualification = models.CharField(max_length=200, blank=True)
    institution           = models.CharField(max_length=200, blank=True)
    year_of_passing       = models.PositiveSmallIntegerField(null=True, blank=True)
    specialization        = models.CharField(max_length=200, blank=True)

    # Experience
    total_experience_years = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    previous_employer      = models.CharField(max_length=200, blank=True)
    previous_designation   = models.CharField(max_length=200, blank=True)
    leaving_reason         = models.TextField(blank=True)

    # Bank — encrypted at rest (see core/encrypted_fields.py). max_length is
    # sized for Fernet ciphertext, not the plaintext value; real format/length
    # validation for these lives in the serializer layer (validate_account_number,
    # validate_ifsc_code), same as before encryption was added.
    account_number      = EncryptedCharField(max_length=255, blank=True)
    ifsc_code           = EncryptedCharField(max_length=255, blank=True)
    bank_name           = models.CharField(max_length=200, blank=True)
    bank_branch_name    = models.CharField(max_length=200, blank=True)
    account_holder_name = models.CharField(max_length=150, blank=True)
    account_type        = models.CharField(max_length=10, choices=ACCOUNT_CHOICES, blank=True)

    # Statutory identity — PII requiring encryption at rest (CLAUDE.md §3).
    # pan_number can never be looked up by exact match against ciphertext
    # (Fernet is non-deterministic) — pan_number_hash is a deterministic
    # blind index used for that instead; see find_conflicting_pan_profile()
    # and save() below, which keeps it in sync automatically.
    name_as_per_aadhar = EncryptedCharField(max_length=255, blank=True, help_text='Name exactly as printed on the Aadhaar card')
    uan_number         = EncryptedCharField(max_length=255, blank=True, help_text='12-digit Universal Account Number issued by EPFO')
    esi_number         = EncryptedCharField(max_length=255, blank=True, help_text='10-digit ESI Insurance Number (IP Number) issued by ESIC')
    pan_number         = EncryptedCharField(
        max_length=255, blank=True,
        help_text='10-character PAN (e.g. ABCDE1234F) — unique per person, encrypted at rest.',
    )
    pan_number_hash    = models.CharField(max_length=64, blank=True, db_index=True)

    # Emergency Contact
    emergency_name         = models.CharField(max_length=150, blank=True)
    emergency_relationship = models.CharField(max_length=50, blank=True)
    emergency_phone        = models.CharField(max_length=20, blank=True)
    emergency_email        = models.EmailField(blank=True)

    # Contact — an additional email for reaching the employee. Contact only:
    # never used for sign-in, password reset, OTP or notifications (those all
    # use User.email). Unique per company, case-insensitively, and never equal
    # to anyone's sign-in email — see set_alternate_email().
    alternate_email        = models.EmailField(max_length=254, blank=True, default='')

    # Birthday wish tracking
    birthday_wish_sent_year = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text='Year in which the last birthday wish email was sent. '
                  'Used to prevent duplicate sends on Celery beat retries.',
    )

    # Values for HR-created custom onboarding fields (see OnboardingFieldConfig
    # below) — these have no real column since HR defines them at runtime with
    # no code deploy, so {field_key: value} lives here instead. Built-in fields
    # (father_name, bank details, etc.) are untouched by this and keep using
    # their own real columns above.
    custom_field_values = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employee_profiles'
        constraints = [
            # The database backstop for two simultaneous saves of the same
            # address: per company (each company is its own schema),
            # case-insensitive, blanks ignored.
            models.UniqueConstraint(
                Lower('alternate_email'),
                condition=~models.Q(alternate_email=''),
                name='uniq_profile_alternate_email_ci',
            ),
        ]

    def __str__(self) -> str:
        return f'Profile — {self.user.email}'

    def save(self, *args, **kwargs):
        # Keep the blind index in sync with pan_number on every save — this
        # runs before get_prep_value() encrypts it, so self.pan_number here
        # is always the current plaintext regardless of whether this row was
        # previously encrypted (see EncryptedCharField's InvalidToken fallback).
        self.pan_number_hash = blind_index(self.pan_number) if self.pan_number else ''

        bank_details_changed = False
        if self.pk:
            previous = EmployeeProfile.objects.filter(pk=self.pk).values('account_number', 'ifsc_code').first()
            if previous:
                bank_details_changed = (
                    (previous['account_number'] and previous['account_number'] != self.account_number)
                    or (previous['ifsc_code'] and previous['ifsc_code'] != self.ifsc_code)
                )

        super().save(*args, **kwargs)

        if bank_details_changed:
            self._alert_bank_details_changed()

    def _alert_bank_details_changed(self) -> None:
        """
        An already-populated bank account number or IFSC was just overwritten
        with a different value — the exact mechanism of payroll diversion
        fraud (quietly redirecting someone's salary by editing their bank
        details). Deliberately does NOT fire on first-time entry (empty ->
        filled), only on an existing value being replaced.

        Set `profile._changed_by = request.user` before calling save() at the
        call site to attribute the change in the audit log; falls back to
        unattributed (still logged, still notifies the employee) if omitted.
        """
        from apps.accounts.models import AuditLog
        actor = getattr(self, '_changed_by', None)
        try:
            AuditLog.objects.create(
                user=actor, action='bank_details_changed', module='employees',
                object_id=str(self.user_id),
                changes={'employee': self.user.employee_id or self.user.email},
                branch=self.user.branch,
            )
        except Exception:
            pass
        try:
            from apps.notifications.models import Notification
            from apps.notifications.signals import _push_live
            notification = Notification.objects.create(
                user=self.user,
                title='Your bank details were changed',
                message=(
                    'Your salary bank account number or IFSC code was just updated on your '
                    'HRMS profile. If you did not make this change, contact HR immediately.'
                ),
                notification_type='security_alert', module='security',
            )
            _push_live(notification)
        except Exception:
            pass


PAN_RE = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$')


def normalize_and_validate_pan(value: str) -> str:
    """
    Uppercase/strip a PAN and check its format (5 letters, 4 digits, 1 letter
    — e.g. ABCDE1234F). Raises ValueError with a user-facing message if
    invalid. Shared by every entry point that can set pan_number (onboarding
    approval, self-service profile, bulk import) so the format check can
    never drift between them.
    """
    value = value.strip().upper()
    if not PAN_RE.match(value):
        raise ValueError('Enter a valid PAN (e.g. ABCDE1234F) — 5 letters, 4 digits, 1 letter.')
    return value


# Shown to candidates and self-service users when their PAN belongs to another
# record — deliberately says nothing about whose record that is.
PAN_ALREADY_REGISTERED_MESSAGE = 'This PAN number is already registered. Please contact HR for assistance.'


def find_conflicting_pan_profile(pan_number: str, exclude_profile_pk=None) -> 'EmployeeProfile | None':
    """
    Return the other EmployeeProfile already holding this PAN, if any.

    PAN is a permanent government ID tied to one real person for life —
    unlike email, it can't legitimately be re-entered differently, so a
    match here always means the same person is being registered twice
    (e.g. re-hired under a new email in a different branch), not a
    coincidence. Global check, not branch-scoped, for exactly that reason.
    """
    if not pan_number:
        return None
    qs = EmployeeProfile.objects.filter(pan_number_hash=blind_index(pan_number)).select_related('user')
    if exclude_profile_pk:
        qs = qs.exclude(pk=exclude_profile_pk)
    return qs.first()


# ─── Alternative email ─────────────────────────────────────────────────────────

ALTERNATE_EMAIL_INVALID_MESSAGE = 'Please enter a valid alternative email address.'
ALTERNATE_EMAIL_TOO_LONG_MESSAGE = 'Email address cannot exceed 254 characters.'
ALTERNATE_EMAIL_SAME_AS_PRIMARY_MESSAGE = 'Alternative email must be different from your primary email.'
EMAIL_ALREADY_ASSOCIATED_MESSAGE = 'This email address is already associated with another employee.'


def normalize_alternate_email(raw) -> str:
    """Trimmed value, '' for blank. Raises ValueError with the message to show."""
    value = (raw or '').strip() if isinstance(raw, str) or raw is None else str(raw).strip()
    if not value:
        return ''
    if len(value) > 254:
        raise ValueError(ALTERNATE_EMAIL_TOO_LONG_MESSAGE)
    from django.core.exceptions import ValidationError as DjangoValidationError
    from django.core.validators import validate_email
    try:
        validate_email(value)
    except DjangoValidationError:
        raise ValueError(ALTERNATE_EMAIL_INVALID_MESSAGE)
    return value


def lock_email_address(email: str) -> None:
    """Serialise every change that sets this address (as a sign-in email or an
    alternative email) until the current transaction ends, so a check-then-save
    can't race another one. No-op outside a transaction."""
    if not email or not connection.in_atomic_block:
        return
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ['hrms-email:' + email.lower()])


def alternate_email_conflict(email: str, user) -> str | None:
    """Why `user` can't use `email` as their alternative email, or None.
    Case-insensitive; this company only (each company is its own schema)."""
    if not email:
        return None
    if user is not None and email.lower() == (user.email or '').lower():
        return ALTERNATE_EMAIL_SAME_AS_PRIMARY_MESSAGE
    user_pk = getattr(user, 'pk', None)
    if User.objects.filter(email__iexact=email).exclude(pk=user_pk).exists():
        return EMAIL_ALREADY_ASSOCIATED_MESSAGE
    if EmployeeProfile.objects.filter(alternate_email__iexact=email).exclude(user_id=user_pk).exists():
        return EMAIL_ALREADY_ASSOCIATED_MESSAGE
    return None


def primary_email_conflict(email: str, user=None) -> str | None:
    """Why `email` can't become `user`'s sign-in email because of alternative
    emails (the sign-in email itself is checked by the caller, as before)."""
    if not email:
        return None
    qs = EmployeeProfile.objects.filter(alternate_email__iexact=email)
    if user is not None and user.pk:
        if qs.filter(user_id=user.pk).exists():
            return 'The primary email must be different from the alternative email.'
        qs = qs.exclude(user_id=user.pk)
    return EMAIL_ALREADY_ASSOCIATED_MESSAGE if qs.exists() else None


def set_alternate_email(profile, raw) -> bool:
    """Validate and save `profile.alternate_email` safely. Returns True when it
    changed. Raises ValueError(message) when the value is refused. '' clears it.

    The check runs again under a per-address lock, and the database's unique
    index catches anything else, so simultaneous saves can't both get the same
    address."""
    from django.db import IntegrityError
    value = normalize_alternate_email(raw)
    if value == (profile.alternate_email or ''):
        return False
    with transaction.atomic():
        if value:
            lock_email_address(value)
            problem = alternate_email_conflict(value, profile.user)
            if problem:
                raise ValueError(problem)
        profile.alternate_email = value
        try:
            with transaction.atomic():
                if profile.pk:
                    profile.save(update_fields=['alternate_email', 'updated_at'])
                else:
                    profile.save()
        except IntegrityError:
            raise ValueError(EMAIL_ALREADY_ASSOCIATED_MESSAGE)
    return True


# ─── Onboarding Field Configuration ────────────────────────────────────────────

class OnboardingFieldConfig(models.Model):
    """
    Per-company configuration for the self-onboarding wizard's steps 0-3
    (Personal, Education, Bank, Emergency — step 4/Documents is a separate,
    file-upload-based flow and isn't covered here). One row per field, tenant-
    scoped like everything else in this app — each company's configuration is
    independent by construction (separate schema), no extra scoping needed.

    is_custom=False rows describe a real EmployeeProfile column (field_key
    matches the model field name exactly) — visible/required/order/label can
    be changed, but the row itself can't be deleted (see the view). is_custom=True
    rows are fields HR created at runtime with no code deploy; their values
    live in EmployeeProfile.custom_field_values instead of a real column.

    is_locked=True fields are shown in the settings UI but visible/required
    can't be changed — for fields the business always wants collected,
    independent of any one HR admin's settings choices.
    """
    TYPE_TEXT      = 'text'
    TYPE_TEXTAREA  = 'textarea'
    TYPE_NUMBER    = 'number'
    TYPE_DATE      = 'date'
    TYPE_DROPDOWN  = 'dropdown'
    TYPE_CHECKBOX  = 'checkbox'
    TYPE_FILE      = 'file'
    FIELD_TYPE_CHOICES = [
        (TYPE_TEXT,     'Text'),
        (TYPE_TEXTAREA, 'Long text'),
        (TYPE_NUMBER,   'Number'),
        (TYPE_DATE,     'Date'),
        (TYPE_DROPDOWN, 'Dropdown'),
        (TYPE_CHECKBOX, 'Checkbox'),
        (TYPE_FILE,     'File / Image'),
    ]

    STEP_PERSONAL  = 0
    STEP_EDUCATION = 1
    STEP_BANK      = 2
    STEP_EMERGENCY = 3
    STEP_CHOICES = [
        (STEP_PERSONAL,  'Personal Information'),
        (STEP_EDUCATION, 'Education & Experience'),
        (STEP_BANK,      'Bank Details'),
        (STEP_EMERGENCY, 'Emergency & Nominee'),
    ]

    field_key  = models.CharField(max_length=64, unique=True)
    label      = models.CharField(max_length=150)
    field_type = models.CharField(max_length=20, choices=FIELD_TYPE_CHOICES, default=TYPE_TEXT)
    # Dropdown choices only, e.g. ["Option A", "Option B"] — ignored for every other field_type.
    options    = models.JSONField(default=list, blank=True)
    # File fields only: whether multiple files may be uploaded for this field
    # (a growing list) vs a single file that's replaced on reupload — ignored
    # for every other field_type, same convention as `options` above.
    allow_multiple = models.BooleanField(default=False)
    step       = models.PositiveSmallIntegerField(choices=STEP_CHOICES)
    order      = models.PositiveSmallIntegerField(default=0)
    visible    = models.BooleanField(default=True)
    required   = models.BooleanField(default=False)
    is_custom  = models.BooleanField(default=False)
    is_locked  = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_onboarding_field_configs'
        ordering = ['step', 'order']

    def __str__(self) -> str:
        return f'{self.label} ({self.field_key})'


class DocumentTypeConfig(models.Model):
    """
    Per-company configuration for onboarding Step 5 (Documents) — the
    sibling of OnboardingFieldConfig for steps 0-3. is_custom=False rows are
    the 7 built-in types seeded by a data migration (matching the values
    EmployeeDocument.TYPE_PAN etc. used to enforce via a `choices=` enum);
    they can be hidden/reordered/required-toggled but never deleted, since
    deleting one would orphan any already-uploaded EmployeeDocument rows of
    that type. is_custom=True rows are types HR adds at runtime.

    Unlike OnboardingFieldConfig, every field here (including the 7
    built-ins) is fully editable — no is_locked=True rows are seeded; the
    column exists for parity with its sibling model and the shared settings
    table UI, not because any type is currently protected.
    """
    type_key       = models.CharField(max_length=64, unique=True)
    label          = models.CharField(max_length=150)
    order          = models.PositiveSmallIntegerField(default=0)
    visible        = models.BooleanField(default=True)
    required       = models.BooleanField(default=False)
    # Single file (replaced on reupload) vs a growing list — same convention
    # as OnboardingFieldConfig.allow_multiple for its file-type fields.
    allow_multiple = models.BooleanField(default=False)
    is_custom      = models.BooleanField(default=False)
    is_locked      = models.BooleanField(default=False)
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_document_type_configs'
        ordering = ['order']

    def __str__(self) -> str:
        return f'{self.label} ({self.type_key})'


# ─── Employee Documents ───────────────────────────────────────────────────────

def _employee_doc_path(instance, filename):
    import os
    schema = getattr(connection, 'schema_name', None) or 'public'
    uid = (
        getattr(instance.user, 'employee_id', None)
        or str(instance.user_id)
    )
    # employee_id is only unique within a company, not globally — the schema
    # prefix stops two tenants' employee "EMP001" from ever landing in the
    # same Cloudinary path.
    return os.path.join(schema, 'employee_documents', str(uid), os.path.basename(filename))


class EmployeeDocument(models.Model):
    # Plain string identifiers for the 7 built-in types seeded by
    # DocumentTypeConfig (see below) — no longer a `choices=` enum on the
    # field itself. What document types actually exist/are allowed is now
    # configurable per tenant via DocumentTypeConfig; these constants just
    # keep the seeded built-ins' type_key values readable in code.
    TYPE_PAN               = 'pan_card'
    TYPE_AADHAAR           = 'aadhaar_card'
    TYPE_DEGREE            = 'degree_certificate'
    TYPE_EXPERIENCE        = 'experience_letter'
    TYPE_PASSPORT_PHOTO    = 'passport_photo'
    TYPE_CANCELLED_CHEQUE  = 'cancelled_cheque'
    TYPE_OTHER             = 'other'

    ALLOWED_MIME_TYPES = {'image/jpeg', 'image/png', 'application/pdf'}
    MAX_FILE_SIZE      = 5 * 1024 * 1024  # 5 MB

    user          = models.ForeignKey(User, on_delete=models.CASCADE, related_name='employee_documents')
    # Validated against DocumentTypeConfig at the view layer, not via a
    # `choices=` enum — max_length matches DocumentTypeConfig.type_key so a
    # custom (HR-added) type's slug always fits.
    document_type = models.CharField(max_length=64)
    # Django's FileField max_length defaults to 100 — _employee_doc_path() embeds
    # the original filename into the stored path, so anything beyond a short name
    # overflows that default (matches file_name's own width for the same reason).
    file          = models.FileField(upload_to=_employee_doc_path, storage=AuthenticatedRawMediaCloudinaryStorage(), max_length=255)
    file_name     = models.CharField(max_length=255)
    file_size     = models.PositiveBigIntegerField()
    uploaded_at   = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employee_documents'
        ordering = ['document_type', '-uploaded_at']

    def __str__(self) -> str:
        return f'{self.user.email} — {self.document_type}'


# ─── Custom Field File Values ─────────────────────────────────────────────────

def _custom_field_file_path(instance, filename):
    import os
    schema = getattr(connection, 'schema_name', None) or 'public'
    uid = (
        getattr(instance.user, 'employee_id', None)
        or str(instance.user_id)
    )
    # Same tenant-prefix reasoning as _employee_doc_path() above; a separate
    # subfolder just keeps ad-hoc custom-field uploads out of the real
    # employee_documents tree rather than mixing the two file families.
    return os.path.join(schema, 'custom_field_files', str(uid), os.path.basename(filename))


class CustomFieldFileValue(models.Model):
    """
    File/image values for OnboardingFieldConfig fields with field_type='file'
    (see OnboardingFieldConfig.TYPE_FILE). Deliberately not folded into
    EmployeeProfile.custom_field_values (a plain JSONField) — that dict holds
    only JSON-primitive values for every other custom field type, and a real
    upload needs its own storage row (Cloudinary path, size, mime validation)
    the same way EmployeeDocument does, not a blob of bytes stuffed into JSON.

    No unique_together on (user, field_key): cardinality is controlled by
    OnboardingFieldConfig.allow_multiple instead, enforced by the view
    (delete-then-create when False, plain create when True) rather than a DB
    constraint, since a single model has to serve both cardinalities
    depending on which field a row belongs to.
    """
    user        = models.ForeignKey(User, on_delete=models.CASCADE, related_name='custom_field_files')
    field_key   = models.CharField(max_length=64)
    file        = models.FileField(upload_to=_custom_field_file_path, storage=AuthenticatedRawMediaCloudinaryStorage(), max_length=255)
    file_name   = models.CharField(max_length=255)
    file_size   = models.PositiveBigIntegerField()
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_custom_field_file_values'
        ordering = ['field_key', '-uploaded_at']

    def __str__(self) -> str:
        return f'{self.user.email} — {self.field_key}'


# ─── Approval Workflow Rules (global defaults) ────────────────────────────────

class ApprovalWorkflowRule(models.Model):
    WORKFLOW_LEAVE                 = 'leave'
    WORKFLOW_EXPENSE               = 'expense'
    WORKFLOW_ATTENDANCE_CORRECTION = 'attendance_correction'
    WORKFLOW_WFH                   = 'wfh'
    # No company default is created automatically: without a Timesheet rule the
    # employee's reporting manager approves (apps.hrms.views.projects).
    WORKFLOW_TIMESHEET             = 'timesheet'
    WORKFLOW_CHOICES = [
        (WORKFLOW_LEAVE,                 'Leave Request'),
        (WORKFLOW_EXPENSE,               'Expense Claim'),
        (WORKFLOW_ATTENDANCE_CORRECTION, 'Attendance Correction'),
        (WORKFLOW_WFH,                   'Work From Home Request'),
        (WORKFLOW_TIMESHEET,             'Timesheet'),
    ]

    workflow_type    = models.CharField(max_length=25, choices=WORKFLOW_CHOICES)
    # Empty = the company default. A branch rule replaces it for the employees of
    # that branch (services_approval.effective_rule); one rule per workflow per branch.
    branch           = models.ForeignKey(
                           'branch.Branch',
                           on_delete=models.CASCADE,
                           null=True,
                           blank=True,
                           related_name='approval_workflow_rules',
                       )
    l1_approver_role = models.ForeignKey(
                           'Role',
                           on_delete=models.SET_NULL,
                           null=True,
                           blank=True,
                           related_name='rules_as_l1',
                       )
    l2_approver_role = models.ForeignKey(
                           'Role',
                           on_delete=models.SET_NULL,
                           null=True,
                           blank=True,
                           related_name='rules_as_l2',
                       )
    # Optional specific person holding the level's role. Empty, inactive or
    # separated = the role-based routing (services_approval.resolve_approver).
    l1_approver_user = models.ForeignKey(
                           User,
                           on_delete=models.SET_NULL,
                           null=True,
                           blank=True,
                           related_name='rules_as_l1_user',
                       )
    l2_approver_user = models.ForeignKey(
                           User,
                           on_delete=models.SET_NULL,
                           null=True,
                           blank=True,
                           related_name='rules_as_l2_user',
                       )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
                     User,
                     on_delete=models.SET_NULL,
                     null=True,
                     blank=True,
                     related_name='approval_rule_updates',
                 )

    class Meta:
        db_table = 'hrms_approval_workflow_rules'
        constraints = [
            models.UniqueConstraint(fields=['workflow_type', 'branch'], name='uniq_approval_rule_workflow_branch'),
            models.UniqueConstraint(fields=['workflow_type'], condition=models.Q(branch__isnull=True),
                                    name='uniq_approval_rule_workflow_default'),
        ]

    def __str__(self) -> str:
        l1_name = self.l1_approver_role.display_name if self.l1_approver_role else 'None'
        return f'{self.get_workflow_type_display()} — L1: {l1_name}'


# ─── Employee Approval Overrides (per-employee) ───────────────────────────────

class EmployeeApprovalOverride(models.Model):
    """Per-employee override for a specific workflow's approvers.
    If l1_override or l2_override is null, the global ApprovalWorkflowRule applies."""

    employee      = models.ForeignKey(
                        User,
                        on_delete=models.CASCADE,
                        related_name='approval_overrides',
                    )
    workflow_type = models.CharField(
                        max_length=25,
                        choices=ApprovalWorkflowRule.WORKFLOW_CHOICES,
                    )
    l1_override   = models.ForeignKey(
                        User,
                        on_delete=models.SET_NULL,
                        null=True,
                        blank=True,
                        related_name='l1_approval_overrides',
                    )
    l2_override   = models.ForeignKey(
                        User,
                        on_delete=models.SET_NULL,
                        null=True,
                        blank=True,
                        related_name='l2_approval_overrides',
                    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
                     User,
                     on_delete=models.SET_NULL,
                     null=True,
                     blank=True,
                     related_name='approval_override_updates',
                 )

    class Meta:
        db_table        = 'hrms_employee_approval_overrides'
        unique_together = ('employee', 'workflow_type')

    def __str__(self) -> str:
        return f'{self.employee.email} — {self.workflow_type}'


class EmailTemplateAttachment(models.Model):
    ALLOWED_MIME_TYPES = {
        'image/jpeg', 'image/png', 'image/gif', 'image/webp',
        'application/pdf',
        'application/msword',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/vnd.ms-excel',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    }

    template    = models.ForeignKey(EmailTemplate, on_delete=models.CASCADE, related_name='attachments')
    file        = models.FileField(upload_to=email_template_attachment_upload_path, storage=AuthenticatedRawMediaCloudinaryStorage())
    filename    = models.CharField(max_length=255)
    mime_type   = models.CharField(max_length=100)
    size        = models.PositiveIntegerField(help_text='File size in bytes')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='uploaded_template_attachments',
    )

    class Meta:
        db_table = 'hrms_email_template_attachments'
        ordering = ['uploaded_at']

    def __str__(self) -> str:
        return self.filename


class EmployeeExperience(models.Model):
    """One previous-employment record. An employee may have any number.

    The first record (lowest `order`) is also kept in EmployeeProfile's
    previous_employer / previous_designation / leaving_reason, so the
    onboarding required-field and fresher rules, and older clients that still
    read or write those single fields, keep working unchanged
    (see apps/accounts/experience.py)."""
    user           = models.ForeignKey(User, on_delete=models.CASCADE, related_name='experiences')
    employer       = models.CharField(max_length=200)
    designation    = models.CharField(max_length=200, blank=True)
    from_date      = models.DateField(null=True, blank=True)
    to_date        = models.DateField(null=True, blank=True)
    leaving_reason = models.TextField(blank=True)
    order          = models.PositiveSmallIntegerField(default=0)
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employee_experiences'
        ordering = ['order', 'id']
        indexes = [models.Index(fields=['user', 'order'], name='emp_experience_user_order_idx')]

    def __str__(self) -> str:
        return f'{self.employer} ({self.designation})' if self.designation else self.employer


class EmployeeNominee(models.Model):
    """One nominee for one nomination type. An employee may have up to 10.

    Same pattern as EmployeeExperience: filled during onboarding and kept on the same
    user account through send-back, resubmission and approval; HR maintains it later
    from the Employee Profile (apps/accounts/nominees.py). Only full_name is required.
    """
    RELATIONSHIP_CHOICES = [
        ('spouse', 'Spouse'), ('father', 'Father'), ('mother', 'Mother'), ('son', 'Son'),
        ('daughter', 'Daughter'), ('brother', 'Brother'), ('sister', 'Sister'), ('other', 'Other'),
    ]
    TYPE_CHOICES = [
        ('pf', 'PF'), ('gratuity', 'Gratuity'), ('insurance', 'Insurance'), ('other', 'Other'),
    ]

    user                  = models.ForeignKey(User, on_delete=models.CASCADE, related_name='nominees')
    full_name             = models.CharField(max_length=150)
    relationship          = models.CharField(max_length=20, choices=RELATIONSHIP_CHOICES, blank=True)
    date_of_birth         = models.DateField(null=True, blank=True)
    gender                = models.CharField(max_length=10, choices=EmployeeProfile.GENDER_CHOICES, blank=True)
    phone                 = models.CharField(max_length=20, blank=True)
    address               = models.TextField(blank=True)
    nomination_type       = models.CharField(max_length=20, choices=TYPE_CHOICES, blank=True)
    nomination_type_other = models.CharField(max_length=100, blank=True)
    percentage            = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    guardian_name         = models.CharField(max_length=150, blank=True)
    guardian_relationship = models.CharField(max_length=50, blank=True)
    guardian_phone        = models.CharField(max_length=20, blank=True)
    order                 = models.PositiveSmallIntegerField(default=0)
    created_at            = models.DateTimeField(auto_now_add=True)
    updated_at            = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employee_nominees'
        ordering = ['order', 'id']
        indexes = [models.Index(fields=['user', 'order'], name='emp_nominee_user_order_idx')]

    def __str__(self) -> str:
        return self.full_name


class EmploymentTypeChange(models.Model):
    """Full-time / Part-time, effective-dated. One row per change, never overwritten
    except a correction on the same effective date; earlier rows stay as history.

    An employee with no row (every employee before this existed) is not set, and is
    treated exactly as before: company attendance rules, every leave policy open.
    Attendance reads the type in force on each date (type_on), so converting from
    1 December never changes how November is calculated, and the reverse change
    (Part-time back to Full-time) works the same way.
    """
    FULL_TIME = 'Full-time'
    PART_TIME = 'Part-time'
    TYPE_CHOICES = [(FULL_TIME, 'Full-time'), (PART_TIME, 'Part-time')]

    employee       = models.ForeignKey(User, on_delete=models.CASCADE, related_name='employment_type_changes')
    employment_type = models.CharField(max_length=12, choices=TYPE_CHOICES)
    effective_from = models.DateField()
    remarks        = models.CharField(max_length=255, blank=True, default='')
    changed_by     = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='employment_type_changes_made',
    )
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employment_type_changes'
        ordering = ['-effective_from']
        constraints = [
            models.UniqueConstraint(fields=['employee', 'effective_from'], name='uniq_employment_type_change_date'),
        ]

    def __str__(self) -> str:
        return f'{self.employee_id}: {self.employment_type} from {self.effective_from}'

    @classmethod
    def types_on(cls, employee_ids, on_date) -> dict:
        """{employee_id: type} on on_date for many employees in one query (not set = absent)."""
        result = {}
        rows = (cls.objects.filter(employee_id__in=list(employee_ids), effective_from__lte=on_date)
                .order_by('employee_id', '-effective_from').values_list('employee_id', 'employment_type'))
        for employee_id, employment_type in rows:
            result.setdefault(employee_id, employment_type)
        return result

    @classmethod
    def type_on(cls, employee_id, on_date) -> str:
        """The employee's employment type on on_date; '' when none was set by then."""
        return (
            cls.objects.filter(employee_id=employee_id, effective_from__lte=on_date)
            .order_by('-effective_from').values_list('employment_type', flat=True).first()
        ) or ''
