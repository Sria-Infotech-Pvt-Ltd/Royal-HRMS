"""A notification is also pushed to the person's phone: only when Firebase is set up and a phone is registered."""
from __future__ import annotations

from unittest import mock

from django.test import TestCase

from apps.accounts.factories import make_role, make_user
from apps.auto_attendance.models import AutoPushToken
from apps.auto_attendance.services import push_sender
from apps.notifications.models import Notification
from apps.notifications.tasks import send_phone_push_task

SENDER = 'apps.auto_attendance.services.push_sender.get_sender'


class PhonePushTests(TestCase):
    def setUp(self):
        self.user = make_user('phone-push@example.com', make_role('phone_push_role', permission_codenames=[]))
        self.notification = Notification.objects.create(
            user=self.user, title='Leave approved', message='Your leave\nfor 24 Dec was approved.',
            notification_type='leave_approved', module='leave', reference_id='abc',
        )

    def _register_phone(self):
        AutoPushToken.objects.create(employee=self.user, token='phone-address')

    def test_nothing_happens_while_firebase_is_not_configured(self):
        self._register_phone()
        with mock.patch(SENDER, return_value=None):
            self.assertEqual(send_phone_push_task.run(str(self.notification.pk)), 'PUSH_NOT_CONFIGURED')

    def test_no_registered_phone_means_no_push(self):
        sender = mock.Mock()
        with mock.patch(SENDER, return_value=sender):
            self.assertEqual(send_phone_push_task.run(str(self.notification.pk)), 'NO_PHONE')
        sender.send.assert_not_called()

    def test_push_carries_title_flat_message_and_open_target(self):
        self._register_phone()
        sender = mock.Mock()
        sender.send.return_value = push_sender.SENT
        with mock.patch(SENDER, return_value=sender):
            self.assertEqual(send_phone_push_task.run(str(self.notification.pk)), push_sender.SENT)
        token, title, body, data = sender.send.call_args.args
        self.assertEqual((token, title, body), ('phone-address', 'Leave approved', 'Your leave for 24 Dec was approved.'))
        self.assertEqual(data['type'], 'NOTIFICATION')
        self.assertEqual(data['module'], 'leave')
        self.assertIsNone(sender.send.call_args.kwargs['channel_id'])

    def test_dead_address_is_deleted(self):
        self._register_phone()
        sender = mock.Mock()
        sender.send.return_value = push_sender.INVALID_TOKEN
        with mock.patch(SENDER, return_value=sender):
            send_phone_push_task.run(str(self.notification.pk))
        self.assertFalse(AutoPushToken.objects.filter(employee=self.user).exists())

    def test_creating_a_notification_queues_the_push_after_commit(self):
        from apps.notifications import signals

        with mock.patch('apps.notifications.tasks.send_phone_push_task.apply_async') as queue, \
                self.captureOnCommitCallbacks(execute=True):
            signals._notify(self.user, 'Hello', 'World', 'general', 'leave')
        queue.assert_called_once()
