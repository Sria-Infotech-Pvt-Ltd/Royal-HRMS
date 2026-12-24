"""Approval-style lists (leave, WFH, expense, separation, face registration, appraisal, timesheets) send the person's photo link,
or null, and never run a photo query per row."""
import datetime
from types import SimpleNamespace

from django.test import RequestFactory, TestCase

from apps.accounts.factories import make_user
from apps.attendance.models import FaceRegistrationRequest
from apps.attendance.models_timesheet import Timesheet
from apps.attendance.serializers_face_registration import FaceRegistrationReadSerializer, FaceRosterEmployeeSerializer
from apps.attendance.services_timesheet_lists import team_rows
from apps.attendance.services_timesheet_missing import missing_rows
from apps.hrms.serializers import ExpenseSerializer, LeaveRequestSerializer, SeparationRequestSerializer, WorkFromHomeRequestSerializer
from apps.performance.serializers_appraisal_rows import AppraisalRowSerializer


class ApprovalPhotoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.request = RequestFactory().get('/', HTTP_HOST='testserver')
        cls.pictured = make_user('photo_a@test.com', employee_id='PH001', branch='PH-Branch')
        cls.plain = make_user('photo_b@test.com', employee_id='PH002', branch='PH-Branch')
        type(cls.pictured).objects.filter(pk=cls.pictured.pk).update(profile_photo='profile_photos/ph001.png')
        cls.pictured.refresh_from_db()

    def link(self, serializer_class):
        serializer = serializer_class(context={'request': self.request})
        with_photo = serializer.get_profile_photo_url(SimpleNamespace(employee=self.pictured, employee_id=self.pictured.pk))
        without = serializer.get_profile_photo_url(SimpleNamespace(employee=self.plain, employee_id=self.plain.pk))
        return with_photo, without

    def test_each_hr_serializer_gives_the_requesters_link_or_null(self):
        for serializer_class in (ExpenseSerializer, LeaveRequestSerializer, WorkFromHomeRequestSerializer, SeparationRequestSerializer,
                                 FaceRegistrationReadSerializer, AppraisalRowSerializer):
            with_photo, without = self.link(serializer_class)
            self.assertTrue(with_photo.startswith('http') and 'ph001.png' in with_photo, serializer_class.__name__)
            self.assertIsNone(without, serializer_class.__name__)
            self.assertIn('profile_photo_url', serializer_class().fields, serializer_class.__name__)

    def test_face_roster_rows_carry_the_link_and_add_no_queries(self):
        people = list(type(self.pictured).objects.filter(pk__in=[self.pictured.pk, self.plain.pk]).order_by('employee_id'))
        with self.assertNumQueries(0):
            rows = FaceRosterEmployeeSerializer(people, many=True, context={'request': self.request}).data
        self.assertIn('ph001.png', rows[0]['profile_photo_url'])
        self.assertIsNone(rows[1]['profile_photo_url'])

    def test_face_registration_rows_do_not_query_per_row(self):
        requests = [FaceRegistrationRequest(employee=person, status='pending') for person in (self.pictured, self.plain, self.pictured)]
        with self.assertNumQueries(0):
            data = [FaceRegistrationReadSerializer(item, context={'request': self.request}).data['profile_photo_url'] for item in requests]
        self.assertEqual([bool(link) for link in data], [True, False, True])

    def test_team_timesheets_carry_the_link_in_one_query(self):
        week = datetime.date(2026, 11, 9)
        sheets = [Timesheet.objects.create(employee=person, week_start=week, status='submitted') for person in (self.pictured, self.plain)]
        sheets = list(Timesheet.objects.select_related('employee', 'approver').filter(pk__in=[s.pk for s in sheets]).order_by('employee__employee_id'))
        with self.assertNumQueries(1):
            rows = team_rows(sheets, self.request)
        self.assertIn('ph001.png', rows[0]['employee']['profile_photo_url'])
        self.assertIsNone(rows[1]['employee']['profile_photo_url'])

    def test_missing_timesheets_carry_the_link_in_two_queries_whatever_the_row_count(self):
        people = [self.pictured, self.plain]
        with self.assertNumQueries(2):  # the sheets lookup and the photo lookup
            rows = missing_rows(people, datetime.date(2026, 11, 9), request=self.request)
        self.assertIn('ph001.png', rows[0]['employee']['profile_photo_url'])
        self.assertIsNone(rows[1]['employee']['profile_photo_url'])
