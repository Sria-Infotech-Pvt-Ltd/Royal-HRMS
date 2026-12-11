"""Admin-issued, single-use enrollment codes. Only a salted hash is stored; wrong, expired and used look identical."""
import hashlib
import hmac
import secrets

ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # 32 symbols, no look-alikes
MAX_ATTEMPTS = 5
DEFAULT_WINDOW_HOURS = 1
MAX_WINDOW_HOURS = 24


def new_code() -> str:
    raw = ''.join(secrets.choice(ALPHABET) for _ in range(8))
    return f'{raw[:4]}-{raw[4:]}'


def normalize(code: str) -> str:
    return ''.join(ch for ch in code if not ch.isspace() and ch != '-').upper()


def new_salt() -> str:
    return secrets.token_urlsafe(12)


def hash_code(code: str, salt: str) -> str:
    return hashlib.sha256((normalize(code) + salt).encode('utf-8')).hexdigest()


def matches(code: str, salt: str, expected_hex: str) -> bool:
    return hmac.compare_digest(hash_code(code, salt), expected_hex)
