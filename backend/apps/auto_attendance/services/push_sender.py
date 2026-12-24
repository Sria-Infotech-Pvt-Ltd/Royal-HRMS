"""Sending one push through Firebase Cloud Messaging (HTTP v1). The service-account key stays in a file named by an environment
variable, outside the repository. The key, the access token and the phone's push address are never logged.

No extra library: the sign-in assertion is built with `cryptography` (already used by device authentication) and sent with `requests`.
"""
import base64
import json
import logging
import time

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.conf import settings

logger = logging.getLogger(__name__)
SENT, INVALID_TOKEN, FAILED = 'sent', 'invalid_token', 'failed'
SCOPE = 'https://www.googleapis.com/auth/firebase.messaging'
TIMEOUT_SECONDS = 5


class SenderError(Exception):
    """The access token could not be obtained (bad key file, network). Never carries secrets."""


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


class FcmSender:
    def __init__(self, project_id: str, credentials_file: str):
        self.project_id, self.credentials_file = project_id, credentials_file
        self._token, self._token_expires = '', 0.0

    def _credentials(self) -> dict:
        try:
            with open(self.credentials_file, encoding='utf-8') as handle:
                data = json.load(handle)
            return {'email': data['client_email'], 'key': data['private_key'], 'uri': data.get('token_uri') or 'https://oauth2.googleapis.com/token'}
        except (OSError, ValueError, KeyError) as exc:
            raise SenderError('The Firebase credentials file cannot be read.') from exc

    def _assertion(self, credentials: dict, now: int) -> str:
        header = _b64(json.dumps({'alg': 'RS256', 'typ': 'JWT'}).encode())
        claims = _b64(json.dumps({'iss': credentials['email'], 'scope': SCOPE, 'aud': credentials['uri'], 'iat': now, 'exp': now + 3600}).encode())
        key = serialization.load_pem_private_key(credentials['key'].encode(), password=None)
        signature = key.sign(f'{header}.{claims}'.encode(), padding.PKCS1v15(), hashes.SHA256())
        return f'{header}.{claims}.{_b64(signature)}'

    def _access_token(self) -> str:
        if self._token and time.time() < self._token_expires - 60:
            return self._token
        credentials = self._credentials()
        try:
            response = requests.post(credentials['uri'], timeout=TIMEOUT_SECONDS, data={
                'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': self._assertion(credentials, int(time.time())),
            })
            response.raise_for_status()
            body = response.json()
            self._token, self._token_expires = body['access_token'], time.time() + int(body.get('expires_in', 3600))
        except (requests.RequestException, ValueError, KeyError) as exc:
            raise SenderError('Firebase sign-in failed.') from exc
        return self._token

    def send(self, token: str, title: str, body: str, data: dict, channel_id: str | None = 'face_verification') -> str:
        """SENT, INVALID_TOKEN (the phone no longer has this address: delete it) or FAILED (try again later)."""
        message = {'message': {
            'token': token, 'notification': {'title': title, 'body': body}, 'data': {key: str(value) for key, value in data.items()},
            'android': {'priority': 'HIGH', 'notification': {'channel_id': channel_id} if channel_id else {}},
        }}
        try:
            response = requests.post(
                f'https://fcm.googleapis.com/v1/projects/{self.project_id}/messages:send', json=message, timeout=TIMEOUT_SECONDS,
                headers={'Authorization': f'Bearer {self._access_token()}'},
            )
        except (SenderError, requests.RequestException):
            logger.warning('Smart Geo push could not be sent (sign-in or network).')
            return FAILED
        if response.status_code == 200:
            return SENT
        error = response.json().get('error', {}) if response.headers.get('content-type', '').startswith('application/json') else {}
        if response.status_code == 404 or (response.status_code == 400 and 'registration token' in str(error.get('message', '')).lower()):
            return INVALID_TOKEN
        logger.warning('Smart Geo push refused by Firebase: status %s', response.status_code)
        return FAILED


def get_sender():
    """The Firebase sender, or None while it is not configured (then no push is attempted and nothing is logged as sent)."""
    project_id = getattr(settings, 'AUTO_ATTENDANCE_FCM_PROJECT_ID', '')
    credentials_file = getattr(settings, 'AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE', '')
    return FcmSender(project_id, credentials_file) if project_id and credentials_file else None
