"""Admin-issued, single-use enrollment codes. Only a salted hash is stored; wrong, expired and used look identical."""
import hashlib
import hmac
import secrets

from django.conf import settings

from apps.auto_attendance.services import rules

ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # 32 symbols, no look-alikes


def max_attempts() -> int:
    return rules.get('enrollment_max_attempts')


def default_window_hours() -> int:
    return rules.get('enrollment_default_window_hours')


def max_window_hours() -> int:
    return rules.get('enrollment_max_window_hours')


def new_code() -> str:
    raw = ''.join(secrets.choice(ALPHABET) for _ in range(8))
    return f'{raw[:4]}-{raw[4:]}'


def normalize(code: str) -> str:
    return ''.join(ch for ch in code if not ch.isspace() and ch != '-').upper()


def new_salt() -> str:
    return secrets.token_urlsafe(12)


def _key() -> bytes:
    """A server-side key (derived from SECRET_KEY, domain-separated): a database leak alone cannot brute-force a live code."""
    return hashlib.sha256(b'auto-attendance-enrollment-code|' + settings.SECRET_KEY.encode('utf-8')).digest()


def hash_code(code: str, salt: str) -> str:
    return hmac.new(_key(), (normalize(code) + '|' + salt).encode('utf-8'), hashlib.sha256).hexdigest()


def matches(code: str, salt: str, expected_hex: str) -> bool:
    return hmac.compare_digest(hash_code(code, salt), expected_hex)
