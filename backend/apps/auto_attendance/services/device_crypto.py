"""Device key parsing, signature verification and the batch-proof v2 canonicalization (reference contract).

Wire formats are the reference package's, unchanged:
  challenge payload  geo-attendance-device-auth-v1 \\n uid \\n challengeId \\n nonce \\n fingerprint \\n appId
  batch proof        geo-attendance-ingest-v2 \\n uid \\n fingerprint \\n sha256hex(canonical events)
"""
import base64
import binascii
import hashlib
import re
import struct
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

AUTH_PREFIX = 'geo-attendance-device-auth-v1'
BATCH_PROOF_PREFIX = 'geo-attendance-ingest-v2'
BATCH_PROOF_VERSION = 2
_BASE64 = re.compile(r'^[A-Za-z0-9+/_-]+={0,2}$')
_MAX_KEY_CHARS = 256
_MAX_SIGNATURE_CHARS = 160
_FINGERPRINT = re.compile(r'^[0-9a-f]{64}$')
_STRING_FIELDS = ('id', 'employeeUid', 'projectId', 'environment', 'officeId')


class CryptoInputError(ValueError):
    """Malformed key/signature input. `code` is machine readable and safe to return."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _decode_base64(value, max_chars: int, code: str) -> bytes:
    if not isinstance(value, str) or not value or len(value) > max_chars or not _BASE64.match(value):
        raise CryptoInputError(code)
    padded = value + '=' * (-len(value) % 4)
    try:
        raw = base64.b64decode(padded.replace('-', '+').replace('_', '/'), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CryptoInputError(code) from exc
    if not raw:
        raise CryptoInputError(code)
    return raw


@dataclass(frozen=True)
class ParsedPublicKey:
    key: ec.EllipticCurvePublicKey
    fingerprint: str
    public_key_b64: str


def parse_public_key(public_key_b64) -> ParsedPublicKey:
    """Accept only a canonical EC P-256 public key in SPKI DER form; the fingerprint is computed here, never trusted."""
    spki = _decode_base64(public_key_b64, _MAX_KEY_CHARS, 'INVALID_PUBLIC_KEY')
    try:
        key = serialization.load_der_public_key(spki)
    except (ValueError, TypeError) as exc:
        raise CryptoInputError('INVALID_PUBLIC_KEY') from exc
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise CryptoInputError('INVALID_PUBLIC_KEY')
    canonical = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    if canonical != spki:  # rejects trailing data a lenient parser might tolerate
        raise CryptoInputError('INVALID_PUBLIC_KEY')
    return ParsedPublicKey(key, hashlib.sha256(spki).hexdigest(), base64.b64encode(spki).decode('ascii'))


def load_stored_key(public_key_b64: str) -> ParsedPublicKey:
    return parse_public_key(public_key_b64)


def verify_signature(key: ec.EllipticCurvePublicKey, payload: str, signature_b64) -> bool:
    """ECDSA P-256 / SHA-256 over the UTF-8 payload, DER signature (Android SHA256withECDSA)."""
    try:
        signature = _decode_base64(signature_b64, _MAX_SIGNATURE_CHARS, 'INVALID_SIGNATURE')
        key.verify(signature, payload.encode('utf-8'), ec.ECDSA(hashes.SHA256()))
        return True
    except (CryptoInputError, InvalidSignature):
        return False


def challenge_payload(employee_uid: str, challenge_id: str, nonce: str, fingerprint: str, app_id: str) -> str:
    return '\n'.join([AUTH_PREFIX, employee_uid, challenge_id, nonce, fingerprint, app_id])


def double_bits_hex(value: float) -> str:
    """16 lowercase hex digits of the big-endian IEEE-754 binary64 of `value`."""
    return struct.pack('>d', value).hex()


def _text_field(value):
    return value if isinstance(value, str) and '|' not in value and '\n' not in value else None


def _int_field(value):
    ok = isinstance(value, int) and not isinstance(value, bool) and abs(value) <= 2 ** 53 - 1
    return str(value) if ok else None


def _optional_number(value):
    if value is None:
        return '-'
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) != float('inf')
    return double_bits_hex(float(value)) if ok else None


def canonical_event_line(event: dict):
    """The v2 canonical line of one event, or None when it cannot be rendered unambiguously."""
    mode = event.get('monitoringMode', 'EMPLOYEE')
    parts = [
        *(_text_field(event.get(name)) for name in _STRING_FIELDS),
        _int_field(event.get('officeConfigVersion')), _int_field(event.get('registrationGeneration')),
        _text_field(event.get('type')), _int_field(event.get('detectedAtMs')),
        _text_field(event.get('source')), _text_field(event.get('classification')), _text_field(mode),
        _optional_number(event.get('latitude')), _optional_number(event.get('longitude')),
        _optional_number(event.get('accuracyMeters')),
    ]
    return None if any(part is None for part in parts) else '|'.join(parts)


def canonical_events(events: list):
    """Lines sorted by id (UTF-16 code-unit order), joined by newline, no trailing newline; None if any is unrenderable."""
    rows = []
    for event in events:
        if not isinstance(event, dict):
            return None
        line = canonical_event_line(event)
        if line is None:
            return None
        rows.append((event['id'], line))
    rows.sort(key=lambda row: row[0].encode('utf-16-be', 'surrogatepass'))
    return '\n'.join(line for _, line in rows)


def batch_proof_message(employee_uid: str, fingerprint: str, canonical: str) -> str:
    digest = hashlib.sha256(canonical.encode('utf-8')).hexdigest()
    return '\n'.join([BATCH_PROOF_PREFIX, employee_uid, fingerprint, digest])


def parse_device_proof(raw):
    """Shape-validate the top-level deviceProof; returns (fingerprint, signature) or raises CryptoInputError."""
    bad = CryptoInputError('invalid_device_proof')
    if not isinstance(raw, dict) or set(raw) - {'v', 'fingerprint', 'signature'}:
        raise bad
    fingerprint, signature = raw.get('fingerprint'), raw.get('signature')
    if raw.get('v') != BATCH_PROOF_VERSION or not isinstance(fingerprint, str) or not _FINGERPRINT.match(fingerprint):
        raise bad
    if not isinstance(signature, str):
        raise bad
    return fingerprint, signature
