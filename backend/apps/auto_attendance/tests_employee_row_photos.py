"""Smart Geo employee rows carry `profilePhotoUrl` (link or null) without a photo query per person."""
from django.test import RequestFactory, TestCase

from apps.accounts.models import User
from apps.auto_attendance.services import admin_branch_ops
from apps.auto_attendance.tests_support import make_branch
from apps.accounts.factories import make_user


class EmployeeRowPhotoTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get('/', HTTP_HOST='testserver')
        self.branch = make_branch('PHO01')
        self.pictured = self.person('sg_a@example.com', 'profile_photos/sg1.png')
        self.plain = self.person('sg_b@example.com')

    def person(self, email, photo=None):
        user = make_user(email)
        User.objects.filter(pk=user.pk).update(branch_fk=self.branch, **({'profile_photo': photo} if photo else {}))
        return User.objects.select_related('branch_fk').get(pk=user.pk)

    def test_row_has_link_for_a_person_with_a_photo_and_null_otherwise(self):
        rows = {row['employeeId']: row for row in admin_branch_ops.employee_rows([self.pictured, self.plain], self.request)}
        self.assertIn('sg1.png', rows[str(self.pictured.pk)]['profilePhotoUrl'])
        self.assertIsNone(rows[str(self.plain.pk)]['profilePhotoUrl'])

    def test_photo_lookup_is_one_query_however_many_people(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def total(people):
            with CaptureQueriesContext(connection) as queries:
                admin_branch_ops.employee_rows(people, self.request)
            return len(queries)
        many = [self.person(f'sg_m{index}@example.com', 'profile_photos/m.png') for index in range(6)]
        self.assertEqual(total([self.plain]), total(many))
