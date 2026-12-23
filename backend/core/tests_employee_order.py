"""Employee lists run by Employee ID, lowest first, as numbers and not as text (core.employee_order)."""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.models import User
from core.employee_order import employee_id_order

# Created (and named) in an order that is wrong by joining, by name and by plain text.
PEOPLE = (('10000073', 'Asha'), ('9000065', 'Bala'), ('9000024', 'Zoya'), ('9000058', 'Chitra'))
EXPECTED = ['9000024', '9000058', '9000065', '10000073']


class EmployeeOrderTests(TestCase):
    def setUp(self):
        cache.clear()
        for code, name in PEOPLE:
            make_user(f'order-{code}@example.com', employee_id=code, full_name=f'Orderly {name}', branch='Order Branch')
        self.client = APIClient()
        self.client.force_authenticate(user=make_user('order-admin@example.com', is_superuser=True))

    def _codes(self, url, **params):
        response = self.client.get(url, {'search': 'Orderly', 'page_size': 50, **params})
        self.assertEqual(response.status_code, 200, response.data)
        return [row['employee_id'] for row in response.data['data']['results']]

    def test_ids_sort_as_numbers_with_blank_ids_last(self):
        make_user('order-none@example.com', full_name='Orderly Aaron')
        people = User.objects.filter(full_name__startswith='Orderly')
        self.assertEqual([p.employee_id for p in people.order_by(*employee_id_order())], [*EXPECTED, ''])
        self.assertEqual([p.employee_id for p in people.order_by(*employee_id_order(descending=True))], [*reversed(EXPECTED), ''])

    def test_directory_and_salary_setup_run_by_employee_id_across_pages(self):
        for url in ('/api/employees/', '/api/payroll/salary-setup/'):
            self.assertEqual(self._codes(url), EXPECTED, url)
            pages = self._codes(url, page_size=2, page=1) + self._codes(url, page_size=2, page=2)
            self.assertEqual(pages, EXPECTED, url)

    def test_attendance_opens_by_employee_id_and_still_sorts_by_name(self):
        self.assertEqual(self._codes('/api/attendance/records/'), EXPECTED)
        self.assertEqual(self._codes('/api/attendance/records/', sort_by='employee_id', sort_dir='desc'), EXPECTED[::-1])
        self.assertEqual(self._codes('/api/attendance/records/', sort_by='name'), ['10000073', '9000065', '9000058', '9000024'])
