"""Rejected-event traces (item 2) and direct HR corrections (item 1)."""
import time
import uuid

from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, User
from apps.auto_attendance.models import AutoAttendanceEvent, AutoCorrection, AutoRejectedEvent
from apps.auto_attendance.services import aggregation, corrections
from apps.auto_attendance.tests_aggregation import CONFIGURED, DayFixture
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase
from apps.auto_attendance.tests_support import make_employee

ADMIN = BASE + 'admin/'


class RejectionTraceTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()

    def rows(self, events):
        response = self.ingest(events)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']['results']

    def test_terminal_rejection_leaves_a_trace_without_location_or_evidence(self):
        future = self.ev(detected_ms=int(time.time() * 1000) + 3_600_000)
        self.assertEqual(self.rows([future])[0]['code'], 'FUTURE_TIMESTAMP')
        trace = AutoRejectedEvent.objects.get()
        self.assertEqual((str(trace.event_id), trace.code, trace.attempts, trace.employee_id), (future['id'], 'FUTURE_TIMESTAMP', 1, self.user.pk))
        self.assertEqual(AutoAttendanceEvent.objects.count(), 0)  # a rejected event is never evidence
        self.assertFalse({'latitude', 'longitude'} & {f.name for f in AutoRejectedEvent._meta.fields})

    def test_retry_of_the_same_rejected_event_counts_attempts_not_rows(self):
        future = self.ev(detected_ms=int(time.time() * 1000) + 3_600_000)
        for _ in range(3):
            self.rows([future])
        trace = AutoRejectedEvent.objects.get()
        self.assertEqual(trace.attempts, 3)

    def test_accepted_and_duplicate_events_leave_no_trace(self):
        event = self.ev()
        self.rows([event])
        self.rows([event, dict(event)])
        self.assertEqual(AutoRejectedEvent.objects.count(), 0)

    def test_unparseable_event_is_traced_without_an_id(self):
        result = self.rows([dict(self.ev(), type='NOPE')])[0]
        self.assertEqual(result['outcome'], 'rejected')
        self.assertEqual(AutoRejectedEvent.objects.count(), 1)

    def test_trace_failure_never_changes_the_response(self):
        from unittest import mock
        from django.db import DatabaseError
        with mock.patch('apps.auto_attendance.services.rejections.AutoRejectedEvent.objects') as manager:
            manager.filter.side_effect = DatabaseError('down')
            manager.create.side_effect = DatabaseError('down')
            result = self.rows([self.ev(detected_ms=int(time.time() * 1000) + 3_600_000)])[0]
        self.assertEqual(result['code'], 'FUTURE_TIMESTAMP')

    def test_admin_sees_traces_inside_scope_only(self):
        self.rows([self.ev(detected_ms=int(time.time() * 1000) + 3_600_000)])
        root = User.objects.create_user(email='root2@example.com', password='x', full_name='Root')
        User.objects.filter(pk=root.pk).update(is_superuser=True)
        root.refresh_from_db()
        client = APIClient()
        client.force_authenticate(root)
        body = client.get(ADMIN + f'employees/{self.user.pk}/rejections/').json()['data']
        self.assertEqual(body['results'][0]['code'] if 'results' in body else body['items'][0]['code'], 'FUTURE_TIMESTAMP')
        plain = APIClient()
        plain.force_authenticate(self.user)
        self.assertEqual(plain.get(ADMIN + f'employees/{self.user.pk}/rejections/').status_code, 404)


@CONFIGURED
class DirectCorrectionTests(DayFixture):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_user(email='hr@example.com', password='x', full_name='HR')
        User.objects.filter(pk=self.boss.pk).update(is_superuser=True)
        self.boss.refresh_from_db()
        self.build_example()
        aggregation.drain()
        self.client = APIClient()
        self.client.force_authenticate(self.boss)
        self.url = ADMIN + f'employees/{self.user.pk}/corrections/'

    def body(self, **over):
        data = {'workingDate': self.day.isoformat(), 'kind': 'ADD_EVENT', 'reason': 'Phone died',
                'payload': {'type': 'CHECK_OUT', 'detectedAtMs': int(self.at(18, 30).timestamp() * 1000)},
                'basisRevision': corrections.current_revision(self.user.pk, self.day)}
        data.update(over)
        return data

    def test_direct_correction_appends_audits_and_never_touches_official_attendance(self):
        before = self.official_counts()
        response = self.client.post(self.url, self.body(), format='json')
        self.assertEqual(response.status_code, 200, response.content)
        row = AutoCorrection.objects.get()
        self.assertEqual((row.kind, row.request_id, row.created_by_id), ('ADD_EVENT', None, self.boss.pk))
        self.assertTrue(AuditLog.objects.filter(module='auto_attendance', action='auto_attendance_direct_correction').exists())
        self.assertEqual(AutoAttendanceEvent.objects.count(), 6)
        self.assertEqual(self.official_counts(), before)

    def test_stale_revision_conflicts(self):
        self.assertEqual(self.client.post(self.url, self.body(), format='json').status_code, 200)
        old = self.client.post(self.url, self.body(basisRevision='0' * 32), format='json')
        self.assertEqual((old.status_code, old.json()['data']['code']), (409, 'REVISION_CONFLICT'))

    def test_admin_cannot_correct_their_own_day(self):
        own = self.boss
        from apps.auto_attendance.services.eligibility import set_eligibility
        set_eligibility(own, is_enabled=True, branch=self.branch, changed_by=None, reason='t')
        response = self.client.post(ADMIN + f'employees/{own.pk}/corrections/', self.body(), format='json')
        self.assertEqual(response.json()['data']['code'], 'SELF_CORRECTION_NOT_ALLOWED')

    def test_permission_scope_and_window(self):
        plain = APIClient()
        plain.force_authenticate(self.user)
        self.assertEqual(plain.post(self.url, self.body(), format='json').status_code, 404)
        from datetime import timedelta
        old = (self.day - timedelta(days=60)).isoformat()
        self.assertEqual(self.client.post(self.url, self.body(workingDate=old), format='json').json()['data']['code'], 'INVALID_DATE')

    def test_target_event_must_belong_to_that_employee_day(self):
        other, _ = make_employee('other@example.com', branch=self.branch)
        foreign = AutoAttendanceEvent.objects.first()
        bad = self.body(kind='EXCLUDE_EVENT', payload={'eventId': str(uuid.uuid4())})
        self.assertEqual(self.client.post(self.url, bad, format='json').json()['data']['code'], 'INVALID_CORRECTION')
        ok = self.body(kind='EXCLUDE_EVENT', payload={'eventId': str(foreign.pk)})
        self.assertEqual(self.client.post(self.url, ok, format='json').status_code, 200)

    def test_unknown_fields_and_reversal(self):
        self.assertEqual(self.client.post(self.url, self.body(extra='x'), format='json').status_code, 400)
        made = self.client.post(self.url, self.body(), format='json').json()['data']['id']
        undone = self.client.post(ADMIN + f'corrections/{made}/reverse/', {'reason': 'mistake'}, format='json')
        self.assertEqual(undone.status_code, 200, undone.content)
        self.assertEqual(AutoCorrection.objects.count(), 2)


@CONFIGURED
class ScopeAndSeparationTests(DayFixture):
    """Branch scope is deny-by-default; reversals and the second approval need a different person."""

    def setUp(self):
        super().setUp()
        self.build_example()
        aggregation.drain()
        self.hr = User.objects.create_user(email='nobranch@example.com', password='x', full_name='HR')
        self.client = APIClient()
        self.client.force_authenticate(self.hr)

    def grant(self, code):
        from apps.accounts.models import Permission
        from unittest import mock
        return mock.patch('apps.auto_attendance.services.scope._has_perm', side_effect=lambda user, perm: perm in code)

    def test_manager_without_a_branch_can_act_on_nobody(self):
        from apps.auto_attendance.services.scope import NO_BRANCH, covers_employee, scope_branch_id
        with self.grant({'auto_attendance.manage', 'auto_attendance.view_evidence'}):
            self.assertEqual(scope_branch_id(self.hr), NO_BRANCH)
            self.assertFalse(covers_employee(self.hr, self.user))
            self.assertEqual(self.client.get(ADMIN + f'employees/{self.user.pk}/evidence/?date={self.day}').status_code, 404)

    def test_all_branches_permission_lifts_the_limit(self):
        from apps.auto_attendance.services.scope import covers_employee, scope_branch_id
        with self.grant({'auto_attendance.manage', 'auto_attendance.manage_all_branches'}):
            self.assertIsNone(scope_branch_id(self.hr))
            self.assertTrue(covers_employee(self.hr, self.user))

    def test_branch_limited_manager_cannot_change_installation_settings(self):
        User.objects.filter(pk=self.hr.pk).update(branch_fk=self.branch)
        self.hr.refresh_from_db()
        with self.grant({'auto_attendance.manage'}):
            self.assertEqual(self.client.put(ADMIN + 'settings/', {'isEnabled': False}, format='json').status_code, 403)

    def test_evidence_reads_are_audited_without_coordinates(self):
        root = User.objects.create_user(email='root3@example.com', password='x', full_name='Root')
        User.objects.filter(pk=root.pk).update(is_superuser=True)
        root.refresh_from_db()
        client = APIClient()
        client.force_authenticate(root)
        self.assertEqual(client.get(ADMIN + f'employees/{self.user.pk}/evidence/?date={self.day}').status_code, 200)
        log = AuditLog.objects.get(action='auto_attendance_evidence_viewed')
        self.assertNotIn('latitude', str(log.changes))

    def test_nobody_can_reverse_a_correction_on_their_own_day(self):
        from apps.auto_attendance.services.errors import AutoApiError
        row = AutoCorrection.objects.create(employee=self.user, working_date=self.day, kind='ACKNOWLEDGE', reason='ok', basis_revision='0' * 32)
        with self.assertRaises(AutoApiError) as caught:
            corrections.reverse_correction(row.pk, by=self.user, reason='undo')
        self.assertEqual(caught.exception.code, 'SELF_CORRECTION_NOT_ALLOWED')

    def test_correction_time_far_from_the_working_day_is_refused(self):
        root = User.objects.create_user(email='root4@example.com', password='x', full_name='Root')
        User.objects.filter(pk=root.pk).update(is_superuser=True)
        root.refresh_from_db()
        client = APIClient()
        client.force_authenticate(root)
        body = {'workingDate': self.day.isoformat(), 'kind': 'ADD_EVENT', 'reason': 'x y z', 'payload': {'type': 'CHECK_OUT', 'detectedAtMs': 4102444800000},
                'basisRevision': corrections.current_revision(self.user.pk, self.day)}
        self.assertEqual(client.post(ADMIN + f'employees/{self.user.pk}/corrections/', body, format='json').json()['data']['code'], 'INVALID_CORRECTION')
        body['payload']['detectedAtMs'] = True
        self.assertEqual(client.post(ADMIN + f'employees/{self.user.pk}/corrections/', body, format='json').json()['data']['code'], 'INVALID_CORRECTION')
