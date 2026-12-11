"""Synthetic fixtures for Smart Geo Attendance tests. No real employee data is ever used."""
import base64
import time
import uuid
from datetime import timedelta

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from apps.accounts.factories import make_user
from apps.auto_attendance.models import AutoAttendanceSettings, BranchGeofenceVersion, EmployeeAutoEligibility
from apps.auto_attendance.services import device_crypto
from apps.auto_attendance.services.eligibility import set_eligibility
from apps.branch.models import Branch, City, State

PROJECT, ENVIRONMENT, APP_ID = 'test-project', 'emulator', 'test.app.id'
OFFICE_LAT, OFFICE_LON = 17.4000000, 78.4000000
CONFIGURED = override_settings(
    AUTO_ATTENDANCE_PROJECT_ID=PROJECT, AUTO_ATTENDANCE_ENVIRONMENT=ENVIRONMENT, AUTO_ATTENDANCE_APP_ID=APP_ID,
    AUTO_ATTENDANCE_DEVICE_TOKEN_ENABLED=True,
)


class SyntheticDevice:
    """A fake phone: a fresh P-256 key that signs like the Android Keystore would."""

    def __init__(self):
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        spki = self.private_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.public_key_b64 = base64.b64encode(spki).decode()
        self.fingerprint = device_crypto.parse_public_key(self.public_key_b64).fingerprint

    def sign(self, message: str) -> str:
        return base64.b64encode(self.private_key.sign(message.encode(), ec.ECDSA(hashes.SHA256()))).decode()

    def sign_challenge(self, uid: str, challenge: dict) -> str:
        return self.sign(device_crypto.challenge_payload(uid, challenge['challengeId'], challenge['nonce'], self.fingerprint, APP_ID))


def make_branch(code='GEO01') -> Branch:
    state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
    city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
    return Branch.objects.create(
        branch_code=code, branch_name=f'Branch {code}', address='Test Address', state=state, city=city,
        latitude=OFFICE_LAT, longitude=OFFICE_LON, allowed_radius_meters=150, geofencing_enabled=True,
    )


def enable_feature(on: bool = True) -> None:
    config = AutoAttendanceSettings.load()
    config.is_enabled = on
    config.save()


def make_employee(email='geo@example.com', branch=None, admin=None):
    """An employee eligible since 30 days ago (history is backdated so ordinary recent events are not 'boundary')."""
    branch = branch or make_branch()
    user = make_user(email, employee_id=email.split('@')[0].upper()[:10])
    row = set_eligibility(user, is_enabled=True, branch=branch, changed_by=admin, reason='test')
    EmployeeAutoEligibility.objects.filter(pk=row.pk).update(effective_from=timezone.now() - timedelta(days=30))
    return user, branch


def event_dict(user, branch, version, *, detected_ms=None, kind='CHECK_IN', event_id=None, **overrides) -> dict:
    event = {
        'id': event_id or str(uuid.uuid4()), 'employeeUid': str(user.pk), 'projectId': PROJECT, 'environment': ENVIRONMENT,
        'officeId': str(branch.pk), 'officeConfigVersion': version.pk, 'registrationGeneration': 1, 'type': kind,
        'detectedAtMs': detected_ms or int(time.time() * 1000) - 60_000, 'source': 'GEOFENCE_TRANSITION',
        'classification': 'BOUNDARY_TRANSITION', 'monitoringMode': 'EMPLOYEE',
        'latitude': OFFICE_LAT, 'longitude': OFFICE_LON, 'accuracyMeters': 20.0, 'attempt': 1,
    }
    event.update(overrides)
    return event


def signed_batch(device: SyntheticDevice, user, events: list) -> dict:
    canonical = device_crypto.canonical_events(events)
    message = device_crypto.batch_proof_message(str(user.pk), device.fingerprint, canonical)
    return {'schemaVersion': 1, 'events': events, 'deviceProof': {'v': 2, 'fingerprint': device.fingerprint, 'signature': device.sign(message)}}


def reset_cache() -> None:
    cache.clear()


def current_geofence(branch):
    """The branch's geofence version, effective since 60 days ago (created directly: history is immutable afterwards)."""
    return BranchGeofenceVersion.objects.create(
        branch=branch, latitude=branch.latitude, longitude=branch.longitude, radius_meters=branch.allowed_radius_meters,
        is_active=True, timezone='Asia/Kolkata', effective_from=timezone.now() - timedelta(days=60),
    )
