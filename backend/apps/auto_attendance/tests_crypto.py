"""Parity of the wire contract with the reference package's published batch-proof v2 test vector (device_binding.md 8.3)."""
import base64
import hashlib

from django.test import SimpleTestCase

from apps.auto_attendance.services import device_crypto as crypto

# ref: documentation/docs/architecture/device_binding.md section 8.3 and test_vectors/functions/test/device_crypto.test.ts
SPKI_B64 = 'MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAECqQ9XoY9rC81cY68wELuWLHtzgnd7Fvix40Dr90SSAAODvGk+FemHDT9DJ7/5tDgvwbH4r8WEMe58nH7/VAIyw=='
FINGERPRINT = 'c90784778b3038ef189dcdcdd32bca74657f70c3545b2a1c93261ca340b01d9a'
CANONICAL = (
    'a1f1c3d4-0000-4000-8000-000000000001|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_IN|1766000000000|GEOFENCE_TRANSITION|'
    'BOUNDARY_TRANSITION|EMPLOYEE|403176671ef30a4e|4053986dc5d63886|402a7be760000000\n'
    'b2f1c3d4-0000-4000-8000-000000000002|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_OUT|1766000600000|GEOFENCE_TRANSITION|'
    'BOUNDARY_TRANSITION|EMPLOYEE|-|-|-'
)
CANONICAL_SHA = 'ef837eceb7ba5a06b7bd4d56e0bf4c78ee63ab58a69dfb81e206685a611ab879'
REFERENCE_SIGNATURE = 'MEUCIQD8yfuLrSVrMzBKWj9GH2m/OJ3o1mlnPUxg+3hyRdfbPAIgYMBF1Sk/YDMxnTF0jSVnW8FqgOzdCxW4byHqn3tT2aM='


def _common(**extra):
    base = {
        'employeeUid': 'uidVec1', 'projectId': 'demo-geo-attendance', 'environment': 'emulator', 'officeId': 'main',
        'officeConfigVersion': 2, 'registrationGeneration': 3, 'source': 'GEOFENCE_TRANSITION',
        'classification': 'BOUNDARY_TRANSITION', 'monitoringMode': 'EMPLOYEE', 'attempt': 3,
    }
    base.update(extra)
    return base


VECTOR_EVENTS = [
    _common(id='b2f1c3d4-0000-4000-8000-000000000002', type='CHECK_OUT', detectedAtMs=1766000600000),
    _common(id='a1f1c3d4-0000-4000-8000-000000000001', type='CHECK_IN', detectedAtMs=1766000000000,
            latitude=17.462511, longitude=78.3817, accuracyMeters=13.241999626159668),
]


class BatchProofVectorTests(SimpleTestCase):
    def test_fingerprint_matches_reference(self):
        self.assertEqual(crypto.parse_public_key(SPKI_B64).fingerprint, FINGERPRINT)

    def test_double_bits_match_reference(self):
        cases = [(17.462511, '403176671ef30a4e'), (78.3817, '4053986dc5d63886'), (13.241999626159668, '402a7be760000000'),
                 (0.0, '0000000000000000'), (-0.0, '8000000000000000'), (0.1, '3fb999999999999a'),
                 (-90.0, 'c056800000000000'), (5e-324, '0000000000000001')]  # a list: 0.0 and -0.0 collide as dict keys
        for value, expected in cases:
            self.assertEqual(crypto.double_bits_hex(value), expected)

    def test_canonical_string_matches_reference_byte_for_byte(self):
        self.assertEqual(crypto.canonical_events(VECTOR_EVENTS), CANONICAL)
        self.assertEqual(hashlib.sha256(CANONICAL.encode()).hexdigest(), CANONICAL_SHA)

    def test_reference_signature_verifies_over_our_message(self):
        message = crypto.batch_proof_message('uidVec1', FINGERPRINT, crypto.canonical_events(VECTOR_EVENTS))
        self.assertTrue(crypto.verify_signature(crypto.parse_public_key(SPKI_B64).key, message, REFERENCE_SIGNATURE))

    def test_any_field_tamper_breaks_the_reference_signature(self):
        key = crypto.parse_public_key(SPKI_B64).key
        for field, value in (('detectedAtMs', 1766000000001), ('latitude', 17.462512), ('type', 'CHECK_OUT'), ('officeConfigVersion', 3)):
            tampered = [dict(e) for e in VECTOR_EVENTS]
            tampered[1][field] = value
            message = crypto.batch_proof_message('uidVec1', FINGERPRINT, crypto.canonical_events(tampered))
            self.assertFalse(crypto.verify_signature(key, message, REFERENCE_SIGNATURE), field)

    def test_attempt_is_not_signed(self):
        bumped = [dict(e, attempt=99) for e in VECTOR_EVENTS]
        self.assertEqual(crypto.canonical_events(bumped), CANONICAL)

    def test_absent_monitoring_mode_reads_as_employee(self):
        stripped = [{k: v for k, v in e.items() if k != 'monitoringMode'} for e in VECTOR_EVENTS]
        self.assertEqual(crypto.canonical_events(stripped), CANONICAL)

    def test_unrenderable_event_is_refused(self):
        self.assertIsNone(crypto.canonical_events([dict(VECTOR_EVENTS[0], id='bad|id')]))

    def test_public_key_validation(self):
        for bad in ('', 'not base64!!', base64.b64encode(b'garbage').decode()):
            with self.assertRaises(crypto.CryptoInputError):
                crypto.parse_public_key(bad)
