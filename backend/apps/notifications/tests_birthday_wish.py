"""A colleague's birthday wish: allowed around the birthday, once per person, never to yourself, plain text only."""
from __future__ import annotations

from datetime import date, timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import BirthdaySettings, EmployeeProfile
from apps.notifications.models import Notification
from apps.notifications.views_birthday_wish import wish_window_date

URL = '/api/notifications/birthday-wish/'


class WishWindowTests(TestCase):
    def test_window_runs_from_a_week_before_to_three_days_after(self):
        today = date(2026, 12, 23)
        self.assertEqual(wish_window_date(date(1990, 12, 30), today), date(2026, 12, 30))
        self.assertIsNone(wish_window_date(date(1990, 12, 31), today))
        self.assertEqual(wish_window_date(date(1990, 12, 20), today), date(2026, 12, 20))
        self.assertIsNone(wish_window_date(date(1990, 12, 19), today))

    def test_birthday_just_after_new_year_is_found_from_december(self):
        self.assertEqual(wish_window_date(date(1990, 1, 1), date(2026, 12, 28)), date(2027, 1, 1))

    def test_leap_day_birthday_falls_on_28_february(self):
        self.assertEqual(wish_window_date(date(2000, 2, 29), date(2027, 2, 27)), date(2027, 2, 28))

    def test_no_date_of_birth_means_no_window(self):
        self.assertIsNone(wish_window_date(None, date(2026, 12, 23)))


class BirthdayWishApiTests(TestCase):
    def setUp(self):
        cache.clear()
        role = make_role('wish_role', permission_codenames=[])
        self.sender = make_user('wish-sender@test.com', role=role, employee_id='W001')
        self.friend = make_user('wish-friend@test.com', role=role, employee_id='W002')
        self.client = APIClient()
        self.client.force_authenticate(self.sender)
        self._set_birthday(self.friend, timezone.localdate() + timedelta(days=2))

    def _set_birthday(self, user, day):
        profile, _ = EmployeeProfile.objects.get_or_create(user=user)
        profile.date_of_birth = date(1990, day.month, day.day)
        profile.save(update_fields=['date_of_birth'])

    def _send(self, employee_id='W002', **extra):
        return self.client.post(URL, {'employee_id': employee_id, **extra}, format='json')

    def test_wish_reaches_the_colleague_as_a_notification_from_the_sender(self):
        response = self._send(message='Have a great day!')
        self.assertEqual(response.status_code, 201)
        note = Notification.objects.get(user=self.friend, notification_type='birthday')
        self.assertEqual((note.message, note.created_by_id), ('Have a great day!', self.sender.pk))
        self.assertTrue(note.reference_id.startswith('wish:'))

    def test_blank_message_gets_a_friendly_default(self):
        self._send()
        self.assertIn('Happy Birthday', Notification.objects.get(user=self.friend).message)

    def test_second_wish_for_the_same_birthday_is_not_sent_again(self):
        self._send()
        again = self._send()
        self.assertEqual((again.status_code, again.data['data']['already_sent']), (200, True))
        self.assertEqual(Notification.objects.filter(user=self.friend).count(), 1)

    def test_wish_to_yourself_is_refused(self):
        self.assertEqual(self._send('W001').status_code, 400)

    def test_too_early_is_refused(self):
        self._set_birthday(self.friend, timezone.localdate() + timedelta(days=30))
        self.assertEqual(self._send().status_code, 400)
        self.assertFalse(Notification.objects.filter(user=self.friend).exists())

    def test_unknown_or_inactive_employee_is_not_found(self):
        self.assertEqual(self._send('NOPE').status_code, 404)
        self.friend.is_active = False
        self.friend.save(update_fields=['is_active'])
        self.assertEqual(self._send().status_code, 404)

    def test_switched_off_feature_is_refused(self):
        settings = BirthdaySettings.get()
        settings.is_enabled = False
        settings.save()
        self.assertEqual(self._send().status_code, 403)

    def test_message_is_limited_and_flattened_to_one_line(self):
        self.assertEqual(self._send(message='x' * 301).status_code, 400)
        self._send(message='Hi\n\n  there')
        self.assertEqual(Notification.objects.get(user=self.friend).message, 'Hi there')

    def test_sign_in_is_required(self):
        self.assertIn(APIClient().post(URL, {'employee_id': 'W002'}, format='json').status_code, (401, 403))

    def test_sent_list_shows_only_my_wishes(self):
        self._send()
        other = APIClient()
        other.force_authenticate(self.friend)
        self.assertEqual(other.get(URL).data['data']['sent'], [])
        sent = self.client.get(URL).data['data']['sent']
        self.assertEqual([row['employee_id'] for row in sent], ['W002'])
