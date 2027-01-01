"""The recovery request contract the mobile team builds against (MOBILE_TEAM_PROMPT.md section 11). Synthetic data only."""
import datetime
import uuid

from rest_framework.test import APIClient

from apps.auto_attendance.models import AutoAttendanceEvent, AutoCorrectionRequest
from apps.auto_attendance.tests_live_admin import LiveAdminBase

URL = '/api/attendance/auto/recovery/'
VIEW_KEYS = {'id', 'employeeId', 'workingDate', 'kind', 'payload', 'reason', 'status', 'basisRevision', 'l1Status', 'l2Status', 'createdAt', 'decidedAt'}


class RecoveryContractTests(LiveAdminBase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.midnight_ms = int(datetime.datetime(self.day.year, self.day.month, self.day.day, tzinfo=datetime.timezone.utc).timestamp() * 1000)
        self.event_id = str(AutoAttendanceEvent.objects.filter(employee=self.user).first().pk)

    def post(self, kind, payload, **extra):
        body = {'workingDate': self.day.isoformat(), 'kind': kind, 'payload': payload, 'reason': 'Phone was off in the lift', **extra}
        return self.client.post(URL, body, format='json')

    def code(self, response):
        return response.json()['data']['code']

    # ---- the three accepted shapes
    def test_add_event(self):
        response = self.post('ADD_EVENT', {'type': 'CHECK_OUT', 'detectedAtMs': self.midnight_ms + 12 * 3600 * 1000})
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()['data']
        self.assertEqual(set(data), VIEW_KEYS)
        # Nobody is placed above this person and their branch has no approver: a company admin decides, as the second level.
        self.assertEqual((data['kind'], data['status'], data['workingDate']), ('ADD_EVENT', 'l2_pending', self.day.isoformat()))
        self.assertEqual(data['payload'], {'type': 'CHECK_OUT', 'detectedAtMs': self.midnight_ms + 12 * 3600 * 1000})
        self.assertEqual(len(data['basisRevision']), 32)

    def test_correct_time(self):
        response = self.post('CORRECT_TIME', {'eventId': self.event_id, 'detectedAtMs': self.midnight_ms + 4 * 3600 * 1000})
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['data']['payload'], {'eventId': self.event_id, 'detectedAtMs': self.midnight_ms + 4 * 3600 * 1000})

    def test_exclude_event(self):
        response = self.post('EXCLUDE_EVENT', {'eventId': self.event_id})
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['data']['payload'], {'eventId': self.event_id})

    def test_extra_payload_keys_are_dropped_not_stored(self):
        response = self.post('EXCLUDE_EVENT', {'eventId': self.event_id, 'note': 'ignored'})
        self.assertEqual(response.json()['data']['payload'], {'eventId': self.event_id})

    # ---- refusals
    def test_bad_payloads_are_invalid_correction(self):
        cases = [
            ('ADD_EVENT', {'type': 'CHECK_SIDEWAYS', 'detectedAtMs': self.midnight_ms + 1000}),
            ('ADD_EVENT', {'type': 'CHECK_IN'}),
            ('ADD_EVENT', {'type': 'CHECK_IN', 'detectedAtMs': 0}),
            ('ADD_EVENT', {'type': 'CHECK_IN', 'detectedAtMs': 'noon'}),
            ('ADD_EVENT', {'type': 'CHECK_IN', 'detectedAtMs': True}),
            ('CORRECT_TIME', {'detectedAtMs': self.midnight_ms + 1000}),
            ('CORRECT_TIME', {'eventId': 5, 'detectedAtMs': self.midnight_ms + 1000}),
            ('EXCLUDE_EVENT', {}),
        ]
        for kind, payload in cases:
            with self.subTest(kind=kind, payload=payload):
                response = self.post(kind, payload)
                self.assertEqual((response.status_code, self.code(response)), (400, 'INVALID_CORRECTION'))
        self.assertFalse(AutoCorrectionRequest.objects.exists())

    def test_time_more_than_two_days_from_the_date_is_refused(self):
        response = self.post('ADD_EVENT', {'type': 'CHECK_IN', 'detectedAtMs': self.midnight_ms + 3 * 24 * 3600 * 1000})
        self.assertEqual(self.code(response), 'INVALID_CORRECTION')

    def test_kind_not_allowed_for_employees(self):
        for kind in ('ACKNOWLEDGE', 'REVERSE'):
            self.assertEqual(self.post(kind, {}).status_code, 400, kind)

    def test_reason_length(self):
        self.assertEqual(self.post('EXCLUDE_EVENT', {'eventId': self.event_id}, reason='ab').status_code, 400)
        self.assertEqual(self.post('EXCLUDE_EVENT', {'eventId': self.event_id}, reason='x' * 301).status_code, 400)

    def test_date_window(self):
        future = self.client.post(URL, {'workingDate': (self.day + datetime.timedelta(days=30)).isoformat(), 'kind': 'EXCLUDE_EVENT', 'payload': {'eventId': self.event_id}, 'reason': 'later'}, format='json')
        old = self.client.post(URL, {'workingDate': (self.day - datetime.timedelta(days=40)).isoformat(), 'kind': 'EXCLUDE_EVENT', 'payload': {'eventId': self.event_id}, 'reason': 'ancient'}, format='json')
        self.assertEqual((self.code(future), self.code(old)), ('INVALID_DATE', 'INVALID_DATE'))

    def test_unknown_top_level_field_is_rejected(self):
        self.assertEqual(self.post('EXCLUDE_EVENT', {'eventId': self.event_id}, basisRevision='a' * 32).status_code, 400)

    # ---- lifecycle
    def test_list_and_cancel(self):
        created = self.post('EXCLUDE_EVENT', {'eventId': self.event_id}).json()['data']
        listed = self.client.get(URL).json()['data']
        self.assertEqual([r['id'] for r in listed['results']], [created['id']])
        cancelled = self.client.post(f"{URL}{created['id']}/cancel/").json()['data']
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertEqual(self.client.post(f"{URL}{created['id']}/cancel/").status_code, 409)   # ALREADY_DECIDED

    def test_cannot_cancel_someone_elses_request(self):
        created = self.post('EXCLUDE_EVENT', {'eventId': self.event_id}).json()['data']
        stranger = APIClient()
        stranger.force_authenticate(self.plain_user)
        self.assertEqual(stranger.post(f"{URL}{created['id']}/cancel/").status_code, 404)

    def test_employee_cannot_decide_their_own_request(self):
        created = self.post('EXCLUDE_EVENT', {'eventId': self.event_id}).json()['data']
        response = self.client.post(f"{URL}{created['id']}/decision/", {'approve': True}, format='json')
        self.assertEqual((response.status_code, self.code(response)), (403, 'NOT_AUTHORIZED'))

    def test_unknown_request_id(self):
        self.assertEqual(self.client.post(f'{URL}{uuid.uuid4()}/cancel/').status_code, 404)
