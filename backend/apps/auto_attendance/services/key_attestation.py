"""Android key attestation for the device key (checked once, when a phone enrols).

At enrolment the phone sends the certificate chain Android issues for the signing key. The chain proves, without any call to Google:
the key was generated inside secure hardware (TEE or StrongBox), it is the very key being enrolled, the request is fresh (the chain
carries the enrolment challenge), the phone booted a verified, locked system, and the key belongs to our app (package name and signing
certificate). The chain must end at a Google attestation root that an administrator has loaded as a rule.

What it does NOT do: it does not ask Google whether a certificate was revoked, and it says nothing about the phone after enrolment
(that would be Play Integrity, not built). It never blocks anyone while the app identity or the roots are not configured.
"""
import base64
import binascii
import logging
from datetime import datetime, timezone

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization

from apps.auto_attendance.services import rules

logger = logging.getLogger(__name__)
KEY_DESCRIPTION_OID = x509.ObjectIdentifier('1.3.6.1.4.1.11129.2.1.17')
TAG_ORIGIN, TAG_ROOT_OF_TRUST, TAG_APPLICATION_ID = 702, 704, 709
LEVELS = {'software': 0, 'tee': 1, 'strongbox': 2}
MAX_CHAIN, MAX_CERT_BYTES = 6, 8192
VERIFIED, FAILED, MISSING, NOT_CONFIGURED, NOT_CHECKED = 'VERIFIED', 'FAILED', 'MISSING', 'NOT_CONFIGURED', 'NOT_CHECKED'


class Unreadable(Exception):
    """The attestation data is not valid DER of the expected shape."""


def _tlv(data: bytes, pos: int):
    """One DER element: (class and constructed bits, tag number, content, next position)."""
    try:
        first = data[pos]
        pos += 1
        number = first & 0x1F
        if number == 0x1F:
            number = 0
            while True:
                byte = data[pos]
                pos += 1
                number = (number << 7) | (byte & 0x7F)
                if not byte & 0x80:
                    break
        length = data[pos]
        pos += 1
        if length & 0x80:
            count = length & 0x7F
            if count == 0 or count > 4:
                raise Unreadable('length')
            length = int.from_bytes(data[pos:pos + count], 'big')
            pos += count
        end = pos + length
        if end > len(data):
            raise Unreadable('length')
        return first & 0xE0, number, data[pos:end], end
    except IndexError:
        raise Unreadable('truncated') from None


def _children(content: bytes) -> list[tuple[int, bytes]]:
    items, pos = [], 0
    while pos < len(content):
        _cls, number, body, pos = _tlv(content, pos)
        items.append((number, body))
    return items


def _integer(content: bytes) -> int:
    return int.from_bytes(content, 'big', signed=True)


def _explicit(authorization_list: bytes, tag: int) -> bytes | None:
    """The inner element of an explicitly tagged field of an authorization list, or None when absent."""
    pos = 0
    while pos < len(authorization_list):
        _cls, number, body, pos = _tlv(authorization_list, pos)
        if number == tag:
            return body
    return None


def parse_key_description(extension: bytes) -> dict:
    """The fields of the Android KeyDescription structure that this check uses."""
    _cls, _number, body, _end = _tlv(extension, 0)
    parts = _children(body)
    if len(parts) < 8:
        raise Unreadable('key description')
    software, tee = parts[6][1], parts[7][1]
    result = {'attestation_level': _integer(parts[1][1]), 'keymaster_level': _integer(parts[3][1]), 'challenge': parts[4][1],
              'origin': None, 'boot_state': None, 'device_locked': None, 'package_names': [], 'signature_digests': []}
    origin = _explicit(tee, TAG_ORIGIN)
    if origin is not None:
        result['origin'] = _integer(_tlv(origin, 0)[2])
    root = _explicit(tee, TAG_ROOT_OF_TRUST)   # only the hardware-enforced list is trusted for the boot state
    if root is not None:
        fields = _children(_tlv(root, 0)[2])
        result['device_locked'] = fields[1][1] != b'\x00'
        result['boot_state'] = _integer(fields[2][1])
    for source in (software, tee):
        wrapped = _explicit(source, TAG_APPLICATION_ID)
        if wrapped is not None:
            packages, digests = _children(_tlv(_tlv(wrapped, 0)[2], 0)[2])
            result['package_names'] = [bytes(_children(item)[0][1]).decode('utf-8', 'replace') for _number, item in _children(packages[1])]
            result['signature_digests'] = [body.hex() for _number, body in _children(digests[1])]
            break
    return result


def _decode_chain(chain: list[str]) -> list[x509.Certificate]:
    if not chain or len(chain) > MAX_CHAIN:
        raise Unreadable('chain size')
    try:
        raw = [base64.b64decode(item, validate=False) for item in chain]
        if any(not 0 < len(item) <= MAX_CERT_BYTES for item in raw):
            raise Unreadable('certificate size')
        return [x509.load_der_x509_certificate(item) for item in raw]
    except (binascii.Error, ValueError) as exc:
        raise Unreadable('certificate') from exc


def _spki(certificate: x509.Certificate) -> bytes:
    return certificate.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def _trusted_roots() -> list[x509.Certificate]:
    text = rules.get('attestation_trusted_roots')
    return x509.load_pem_x509_certificates(text.encode('ascii')) if text else []


def _chain_problems(certificates: list[x509.Certificate], roots: list[x509.Certificate], now: datetime) -> list[str]:
    problems = []
    if any(not c.not_valid_before_utc <= now <= c.not_valid_after_utc for c in certificates):
        problems.append('CERT_EXPIRED')
    try:
        for child, parent in zip(certificates, certificates[1:]):
            child.verify_directly_issued_by(parent)
    except (InvalidSignature, ValueError, TypeError):
        return problems + ['CHAIN_INVALID']
    top = certificates[-1]
    trusted = any(_spki(top) == _spki(root) for root in roots)
    for root in ([] if trusted else roots):
        try:
            top.verify_directly_issued_by(root)
            trusted = True
            break
        except (InvalidSignature, ValueError, TypeError):
            continue
    return problems if trusted else problems + ['CHAIN_NOT_TRUSTED']


def _description_problems(found: dict, expected_challenge: bytes) -> list[str]:
    problems = []
    if found['challenge'] != expected_challenge:
        problems.append('CHALLENGE_MISMATCH')
    minimum = LEVELS[rules.get('attestation_min_security_level')]
    if min(found['attestation_level'], found['keymaster_level']) < minimum:
        problems.append('SECURITY_LEVEL_LOW')
    if found['origin'] not in (None, 0):
        problems.append('KEY_NOT_GENERATED_ON_DEVICE')
    if rules.get('attestation_require_locked_boot'):
        if found['boot_state'] != 0:
            problems.append('BOOT_NOT_VERIFIED')
        if found['device_locked'] is not True:
            problems.append('DEVICE_UNLOCKED')
    if rules.get('attestation_package_name') not in found['package_names']:
        problems.append('WRONG_APP_PACKAGE')
    if not set(rules.get('attestation_signing_digests').split(',')) & set(found['signature_digests']):
        problems.append('WRONG_APP_SIGNATURE')
    return problems


def evaluate(chain: list[str] | None, public_key_b64: str, challenge: str, now: datetime | None = None) -> dict:
    """The attestation verdict for a phone that is enrolling. Never raises; never contains the certificates."""
    now = now or datetime.now(timezone.utc)
    if not (rules.get('attestation_package_name') and rules.get('attestation_signing_digests') and rules.get('attestation_trusted_roots')):
        return {'status': NOT_CONFIGURED, 'reasons': []}
    if not chain:
        return {'status': MISSING, 'reasons': ['MISSING']}
    try:
        certificates = _decode_chain(chain)
        extension = certificates[0].extensions.get_extension_for_oid(KEY_DESCRIPTION_OID).value.value
        found = parse_key_description(extension)
        problems = _chain_problems(certificates, _trusted_roots(), now)
        if _spki(certificates[0]) != base64.b64decode(public_key_b64):
            problems.append('KEY_MISMATCH')
        problems += _description_problems(found, challenge.encode('utf-8'))
    except x509.ExtensionNotFound:
        return {'status': FAILED, 'reasons': ['NO_ATTESTATION_EXTENSION']}
    except (Unreadable, ValueError, TypeError):
        return {'status': FAILED, 'reasons': ['UNREADABLE']}
    detail = {'securityLevel': min(found['attestation_level'], found['keymaster_level']), 'bootState': found['boot_state'],
              'deviceLocked': found['device_locked']}
    return {'status': FAILED if problems else VERIFIED, 'reasons': problems, **detail}
