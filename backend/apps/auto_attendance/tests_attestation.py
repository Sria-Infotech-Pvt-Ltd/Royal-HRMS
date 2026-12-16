"""Android key attestation at enrolment: the verdict, every failure reason, the three modes, and the HR list. Synthetic chains only."""
import base64
import datetime
import hashlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from apps.auto_attendance.models import AutoAttendanceRules, AutoDevice
from apps.auto_attendance.services import key_attestation, rules
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase
from apps.auto_attendance.tests_live_admin import LiveAdminBase
from apps.auto_attendance.tests_support import CONFIGURED, SyntheticDevice

PACKAGE = 'com.example.geoapp'
DIGEST = hashlib.sha256(b'signing certificate').hexdigest()
NONCE = 'nonce-from-the-enrolment-challenge'


# ---- a small DER writer, so the tests do not depend on the parser they are testing
def _len(n):
    return bytes([n]) if n < 128 else bytes([0x80 | len(n.to_bytes(2, 'big'))]) + n.to_bytes(2, 'big')


def tlv(tag: bytes, body: bytes) -> bytes:
    return tag + _len(len(body)) + body


def integer(n): return tlv(b'\x02', n.to_bytes(2, 'big', signed=True))
def enum(n): return tlv(b'\x0a', bytes([n]))
def octet(b): return tlv(b'\x04', b)
def boolean(v): return tlv(b'\x01', b'\xff' if v else b'\x00')
def seq(*parts): return tlv(b'\x30', b''.join(parts))
def sets(*parts): return tlv(b'\x31', b''.join(parts))


def explicit(number: int, inner: bytes) -> bytes:
    groups = []
    while True:
        groups.insert(0, number & 0x7F)
        number >>= 7
        if not number:
            break
    encoded = bytes([g | 0x80 for g in groups[:-1]] + [groups[-1]])
    return tlv(b'\xbf' + encoded, inner)


def key_description(challenge=NONCE, package=PACKAGE, digest=DIGEST, boot=0, locked=True, level=1, origin=0) -> bytes:
    application = octet(seq(sets(seq(octet(package.encode()), integer(1))), sets(octet(bytes.fromhex(digest)))))
    software = seq(explicit(709, application))
    root = seq(octet(b'k' * 32), boolean(locked), enum(boot), octet(b'h' * 32))
    tee = seq(explicit(702, integer(origin)), explicit(704, root))
    return seq(integer(4), enum(level), integer(4), enum(level), octet(challenge.encode()), octet(b''), software, tee)


def _name(text):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def _cert(subject, issuer, public_key, signer, days=(-1, 365), extension=None):
    now = datetime.datetime.now(datetime.timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(_name(issuer)).public_key(public_key)
               .serial_number(x509.random_serial_number()).not_valid_before(now + datetime.timedelta(days=days[0]))
               .not_valid_after(now + datetime.timedelta(days=days[1])))
    if extension is not None:
        builder = builder.add_extension(x509.UnrecognizedExtension(key_attestation.KEY_DESCRIPTION_OID, extension), critical=False)
    return builder.sign(signer, hashes.SHA256())


class Pki:
    """A fake Google root and intermediate, and a way to mint leaf chains for a given device key."""

    def __init__(self):
        self.root_key, self.mid_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
        self.root = _cert('Root', 'Root', self.root_key.public_key(), self.root_key)
        self.mid = _cert('Mid', 'Root', self.mid_key.public_key(), self.root_key)

    @property
    def root_pem(self) -> str:
        return self.root.public_bytes(serialization.Encoding.PEM).decode()

    def chain(self, device: SyntheticDevice, days=(-1, 365), **description) -> list[str]:
        leaf = _cert('Leaf', 'Mid', device.private_key.public_key(), self.mid_key, days, key_description(**description))
        return [base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode() for c in (leaf, self.mid, self.root)]


def save_rules(**values):
    AutoAttendanceRules.objects.update_or_create(pk=1, defaults={'values': values})
    rules.clear_cache()


def configured(pki, **extra):
    save_rules(attestation_package_name=PACKAGE, attestation_signing_digests=DIGEST, attestation_trusted_roots=pki.root_pem, **extra)


class EvaluateTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(rules.clear_cache)
        self.pki, self.device = Pki(), SyntheticDevice()
        configured(self.pki)

    def verdict(self, chain=None, device=None, now=None, challenge=NONCE):
        device = device or self.device
        return key_attestation.evaluate(chain if chain is not None else self.pki.chain(device), device.public_key_b64, challenge, now)

    def reasons(self, **description):
        return self.verdict(self.pki.chain(self.device, **description))['reasons']

    def test_a_good_chain_is_verified(self):
        result = self.verdict()
        self.assertEqual((result['status'], result['reasons'], result['securityLevel'], result['bootState'], result['deviceLocked']), ('VERIFIED', [], 1, 0, True))

    def test_each_weakness_is_named(self):
        cases = {
            'CHALLENGE_MISMATCH': dict(challenge='another'), 'WRONG_APP_PACKAGE': dict(package='com.evil.app'),
            'WRONG_APP_SIGNATURE': dict(digest=hashlib.sha256(b'other').hexdigest()), 'BOOT_NOT_VERIFIED': dict(boot=2),
            'DEVICE_UNLOCKED': dict(locked=False), 'SECURITY_LEVEL_LOW': dict(level=0), 'KEY_NOT_GENERATED_ON_DEVICE': dict(origin=1),
        }
        for reason, description in cases.items():
            with self.subTest(reason=reason):
                self.assertIn(reason, self.reasons(**description))
                self.assertEqual(self.verdict(self.pki.chain(self.device, **description))['status'], 'FAILED')

    def test_strongbox_can_be_required_and_locked_boot_can_be_relaxed(self):
        configured(self.pki, attestation_min_security_level='strongbox')
        self.assertEqual(self.reasons(level=1), ['SECURITY_LEVEL_LOW'])
        self.assertEqual(self.reasons(level=2), [])
        configured(self.pki, attestation_require_locked_boot=False)
        self.assertEqual(self.reasons(boot=2, locked=False), [])

    def test_a_chain_for_another_key_is_refused(self):
        stranger = SyntheticDevice()
        self.assertIn('KEY_MISMATCH', self.verdict(self.pki.chain(stranger))['reasons'])

    def test_a_chain_from_an_untrusted_root_is_refused(self):
        other = Pki()
        self.assertIn('CHAIN_NOT_TRUSTED', self.verdict(other.chain(self.device))['reasons'])

    def test_a_broken_chain_and_an_expired_one(self):
        chain = self.pki.chain(self.device)
        other = Pki()
        self.assertIn('CHAIN_INVALID', self.verdict([chain[0], other.chain(self.device)[1], chain[2]])['reasons'])
        later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=800)
        self.assertIn('CERT_EXPIRED', self.verdict(now=later)['reasons'])

    def test_missing_unreadable_and_extensionless_chains(self):
        self.assertEqual(key_attestation.evaluate(None, self.device.public_key_b64, NONCE)['status'], 'MISSING')
        self.assertEqual(key_attestation.evaluate(['bm90IGEgY2VydA=='], self.device.public_key_b64, NONCE)['reasons'], ['UNREADABLE'])
        plain = _cert('Leaf', 'Mid', self.device.private_key.public_key(), self.pki.mid_key)
        chain = [base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode() for c in (plain, self.pki.mid, self.pki.root)]
        self.assertEqual(key_attestation.evaluate(chain, self.device.public_key_b64, NONCE)['reasons'], ['NO_ATTESTATION_EXTENSION'])
        self.assertEqual(key_attestation.evaluate(['A' * 9000] * 2, self.device.public_key_b64, NONCE)['reasons'], ['UNREADABLE'])
        self.assertEqual(key_attestation.evaluate(['QQ=='] * 7, self.device.public_key_b64, NONCE)['reasons'], ['UNREADABLE'])

    def test_without_app_identity_or_roots_nothing_is_judged(self):
        for blank in ('attestation_package_name', 'attestation_signing_digests', 'attestation_trusted_roots'):
            values = {'attestation_package_name': PACKAGE, 'attestation_signing_digests': DIGEST, 'attestation_trusted_roots': self.pki.root_pem}
            values.pop(blank)
            save_rules(**values)
            self.assertEqual(self.verdict()['status'], 'NOT_CONFIGURED', blank)


@CONFIGURED
class EnrollTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(rules.clear_cache)
        self.pki = Pki()

    def enroll_with(self, chain_for=None, **description):
        """Enrol like the base helper, with an attestation chain built for the challenge the server issued."""
        from apps.auto_attendance.services import device_lifecycle
        code = device_lifecycle.open_enrollment(self.user, self.user, window_hours=1, reason='test')['enrollmentCode']
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json').json()['data']
        body = {
            'challengeId': challenge['challengeId'], 'publicKey': self.phone.public_key_b64,
            'signature': self.phone.sign_challenge(str(self.user.pk), challenge), 'enrollmentCode': code,
            'metadata': {'manufacturer': 'X', 'model': 'Y', 'androidVersion': '14', 'appVersion': '1.0'},
        }
        if chain_for is not False:
            description.setdefault('challenge', challenge['nonce'])
            body['attestation'] = self.pki.chain(self.phone, **description)
        return self.session.post(BASE + 'device/enroll/', body, format='json')

    def stored(self):
        return AutoDevice.objects.get(revoked_at__isnull=True)

    def test_record_mode_keeps_the_verdict_and_never_blocks(self):
        configured(self.pki)   # attestation_mode defaults to record
        self.assertEqual(self.enroll_with(boot=2).json()['data']['state'], 'authorized')
        device = self.stored()
        self.assertEqual((device.attestation_status, device.attestation_detail['reasons']), ('FAILED', ['BOOT_NOT_VERIFIED']))
        self.assertIsNotNone(device.attested_at)

    def test_a_good_chain_is_recorded_as_verified(self):
        configured(self.pki)
        self.enroll_with()
        self.assertEqual(self.stored().attestation_status, 'VERIFIED')

    def test_enrolling_without_a_chain_is_recorded_as_missing_when_configured(self):
        configured(self.pki)
        self.assertEqual(self.enroll_with(chain_for=False).json()['data']['state'], 'authorized')
        self.assertEqual(self.stored().attestation_status, 'MISSING')

    def test_not_configured_is_recorded_and_not_blocking_even_in_enforce_mode(self):
        save_rules(attestation_mode='enforce')
        self.assertEqual(self.enroll_with(chain_for=False).json()['data']['state'], 'authorized')
        self.assertEqual(self.stored().attestation_status, 'NOT_CONFIGURED')

    def test_enforce_mode_refuses_a_failing_or_missing_proof_and_accepts_a_good_one(self):
        configured(self.pki, attestation_mode='enforce')
        for response in (self.enroll_with(boot=2), self.enroll_with(chain_for=False)):
            self.assertEqual((response.status_code, response.json()['data']['code']), (403, 'DEVICE_ATTESTATION_FAILED'))
            self.assertFalse(AutoDevice.objects.exists())
        self.assertEqual(self.enroll_with().json()['data']['state'], 'authorized')
        self.assertEqual(self.stored().attestation_status, 'VERIFIED')

    def test_off_mode_skips_the_check(self):
        configured(self.pki, attestation_mode='off')
        self.enroll_with(boot=2)
        self.assertEqual(self.stored().attestation_status, 'NOT_CHECKED')

    def test_the_certificates_are_never_stored_and_the_device_view_shows_the_verdict(self):
        configured(self.pki)
        self.enroll_with(boot=2)
        device = self.stored()
        self.assertNotIn('MII', str(device.attestation_detail) + str(device.metadata))
        view = self.session.get(BASE + 'device/status/').json()['data']
        self.assertEqual(view['device']['attestation']['status'], 'FAILED')

    def test_the_chain_field_is_limited(self):
        configured(self.pki)
        response = self.session.post(BASE + 'device/enroll/', {'challengeId': 'a' * 32, 'publicKey': self.phone.public_key_b64, 'signature': 'AA==',
                                                                 'metadata': {}, 'attestation': ['QQ=='] * 7}, format='json')
        self.assertEqual(response.status_code, 400)


class RuleTests(DeviceFlowBase):
    def test_new_rules_are_validated(self):
        self.addCleanup(rules.clear_cache)
        pki = Pki()
        rules.update_rules(None, {'attestation_trusted_roots': pki.root_pem, 'attestation_signing_digests': f'{DIGEST.upper()}, {DIGEST}', 'attestation_mode': 'enforce'})
        self.assertEqual(rules.get('attestation_signing_digests'), f'{DIGEST},{DIGEST}')
        for bad in ({'attestation_mode': 'strict'}, {'attestation_signing_digests': 'abc'}, {'attestation_trusted_roots': 'not a certificate'},
                    {'attestation_min_security_level': 'software'}, {'attestation_signing_digests': ','.join([DIGEST] * 6)}):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                rules.update_rules(None, bad)
        rules.update_rules(None, {'attestation_trusted_roots': '', 'attestation_signing_digests': ''})


@CONFIGURED
class AdminListTests(LiveAdminBase):
    def test_lists_unverified_phones_with_counts_and_needs_permission(self):
        self.addCleanup(rules.clear_cache)
        AutoDevice.objects.update(attestation_status='FAILED', attestation_detail={'reasons': ['DEVICE_UNLOCKED']})
        data = self.root.get(BASE + 'admin/attestation/').json()['data']
        self.assertEqual((data['mode'], data['counts'], [r['reasons'] for r in data['results']]), ('record', {'FAILED': 1}, [['DEVICE_UNLOCKED']]))
        AutoDevice.objects.update(attestation_status='VERIFIED')
        self.assertEqual(self.root.get(BASE + 'admin/attestation/').json()['data']['results'], [])
        self.assertEqual(len(self.root.get(BASE + 'admin/attestation/?status=VERIFIED').json()['data']['results']), 1)
        self.assertEqual(self.plain.get(BASE + 'admin/attestation/').status_code, 403)


@CONFIGURED
class ConfigRecoveryWindowTests(DeviceFlowBase):
    def test_config_tells_the_phone_how_far_back_a_correction_may_go(self):
        self.addCleanup(rules.clear_cache)
        self.assertEqual(self.session.get(BASE + 'config/').json()['data']['recovery'], {'lookbackDays': 31})
        save_rules(recovery_lookback_days=10)
        self.assertEqual(self.session.get(BASE + 'config/').json()['data']['recovery'], {'lookbackDays': 10})
