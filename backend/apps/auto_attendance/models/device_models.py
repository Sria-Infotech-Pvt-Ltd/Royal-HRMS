"""Device registry (durable authorization state) and registered device periods."""
import uuid

from django.conf import settings
from django.db import models


class AutoDeviceRegistry(models.Model):
    """One row per employee: the durable server-side device authorization record.

    `authorization_epoch` is bumped whenever the employee's authorization must be re-proved (logout,
    password change, deactivation). `auth_version` is bumped on revoke/replace. Both are checked live on
    every token issue and every ingest request, so a cache expiry can never re-open an ended session.
    """

    STATE_NONE = 'none'
    STATE_ACTIVE = 'active'
    STATE_SUSPENDED = 'suspended'
    STATE_REVOKED = 'revoked'
    STATE_CHOICES = [
        (STATE_NONE, 'No device'), (STATE_ACTIVE, 'Active'), (STATE_SUSPENDED, 'Suspended'), (STATE_REVOKED, 'Revoked'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='auto_device_registry')
    state = models.CharField(max_length=10, choices=STATE_CHOICES, default=STATE_NONE)
    auth_version = models.PositiveIntegerField(default=0)
    authorization_epoch = models.PositiveIntegerField(default=1)
    registration_generation = models.PositiveIntegerField(default=0)
    binding_enforced = models.BooleanField(default=False)
    authorized_at = models.DateTimeField(null=True, blank=True)
    # Nullable on purpose: the validity period of the authorization is a pending business decision.
    authorization_expires_at = models.DateTimeField(null=True, blank=True)
    # Admin-issued, single-use enrollment code: only a salted hash is stored.
    enrollment_code_hash = models.CharField(max_length=64, blank=True, default='')
    enrollment_code_salt = models.CharField(max_length=32, blank=True, default='')
    enrollment_expires_at = models.DateTimeField(null=True, blank=True)
    enrollment_failed_attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_device_registry'

    def __str__(self) -> str:
        return f'Device registry of {self.employee_id} ({self.state})'


class AutoDevice(models.Model):
    """One registered device period. Rows are never deleted; `revoked_at` closes a period."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    registry = models.ForeignKey(AutoDeviceRegistry, on_delete=models.PROTECT, related_name='devices')
    fingerprint = models.CharField(max_length=64, db_index=True)
    public_key_b64 = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    registration_generation = models.PositiveIntegerField()
    auth_version_at_registration = models.PositiveIntegerField()
    registered_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoke_reason = models.CharField(max_length=300, blank=True, default='')
    # Key attestation verdict recorded at enrolment (services/key_attestation.py): VERIFIED, FAILED, MISSING, NOT_CONFIGURED or NOT_CHECKED.
    attestation_status = models.CharField(max_length=16, default='NOT_CHECKED')
    attestation_detail = models.JSONField(default=dict, blank=True)   # reasons and hardware facts only; never the certificates
    attested_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_device'
        indexes = [models.Index(fields=['registry', '-registered_at'], name='auto_device_reg_idx')]
        constraints = [
            models.UniqueConstraint(
                fields=['registry'], condition=models.Q(revoked_at__isnull=True), name='auto_device_one_active',
            ),
            models.UniqueConstraint(
                fields=['fingerprint'], condition=models.Q(revoked_at__isnull=True), name='auto_device_key_one_employee',
            ),
        ]

    def __str__(self) -> str:
        return f'Device {self.fingerprint[:12]} of registry {self.registry_id}'
