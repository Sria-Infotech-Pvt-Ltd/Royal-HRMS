"""
OT Entry — "Approved By" is mandatory, like the employee.

The serializer refuses a missing or blank approver, and create_overtime refuses
an approver it cannot find instead of silently saving a Pending entry.
"""
from __future__ import annotations

from datetime import date, time

from django.test import TestCase

from apps.accounts.factories import make_user
from apps.attendance.models import AttendanceOvertime
from apps.attendance.serializers_hr import OvertimeWriteSerializer
from apps.attendance.services_hr_ops import create_overtime


def _payload(**overrides) -> dict:
    payload = {
        'employee_id': 'EMP88001', 'date': '2026-01-05', 'ot_type': 'regular',
        'ot_start': '18:00', 'ot_end': '20:00', 'approved_by': 'EMP88002', 'reason': 'Month-end close',
    }
    payload.update(overrides)
    return payload


class OvertimeApproverSerializerTests(TestCase):
    def test_complete_payload_is_valid(self):
        serializer = OvertimeWriteSerializer(data=_payload())
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_missing_approver_is_refused(self):
        payload = _payload()
        del payload['approved_by']
        serializer = OvertimeWriteSerializer(data=payload)
        self.assertFalse(serializer.is_valid())
        self.assertEqual(serializer.errors['approved_by'], ['Please select an approver.'])

    def test_blank_approver_is_refused(self):
        serializer = OvertimeWriteSerializer(data=_payload(approved_by=''))
        self.assertFalse(serializer.is_valid())
        self.assertEqual(serializer.errors['approved_by'], ['Please select an approver.'])


class OvertimeApproverServiceTests(TestCase):
    def setUp(self):
        self.employee = make_user('otapproveremp@test.com', full_name='Asha Rao')
        self.employee.employee_id = 'EMP88001'
        self.employee.save(update_fields=['employee_id'])
        self.approver = make_user('otapproverhr@test.com', full_name='Hema Rao')
        self.approver.employee_id = 'EMP88002'
        self.approver.save(update_fields=['employee_id'])

    def _data(self, **overrides) -> dict:
        data = {
            'employee_id': 'EMP88001', 'date': date(2026, 1, 6), 'ot_type': AttendanceOvertime.OT_TYPE_REGULAR,
            'ot_start': time(18, 0), 'ot_end': time(20, 0), 'approved_by': 'EMP88002', 'reason': 'Month-end close',
        }
        data.update(overrides)
        return data

    def test_entry_with_approver_is_saved_as_approved(self):
        ot_entry = create_overtime(self._data(), created_by=self.approver)
        self.assertEqual(ot_entry.approved_by_id, self.approver.pk)
        self.assertEqual(ot_entry.status, AttendanceOvertime.STATUS_APPROVED)

    def test_blank_approver_is_refused_and_nothing_is_saved(self):
        with self.assertRaisesMessage(ValueError, 'Please select an approver.'):
            create_overtime(self._data(approved_by=''), created_by=self.approver)
        self.assertFalse(AttendanceOvertime.objects.filter(employee=self.employee).exists())

    def test_unknown_approver_is_refused_and_nothing_is_saved(self):
        with self.assertRaisesMessage(ValueError, "Approver 'NOBODY' not found."):
            create_overtime(self._data(approved_by='NOBODY'), created_by=self.approver)
        self.assertFalse(AttendanceOvertime.objects.filter(employee=self.employee).exists())
