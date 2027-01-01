"""A new-phone-code request tells the Smart Geo managers who can answer it. Synthetic people only; no real push is sent."""
from unittest import mock

from apps.accounts.factories import make_user
from apps.auto_attendance.services import phone_code_requests
from apps.auto_attendance.tests_device_flow import DeviceFlowBase
from apps.notifications.models import Notification

PUSH = 'apps.notifications.tasks.send_phone_push_task.apply_async'


def notices_for(user):
    return Notification.objects.filter(user=user, reference_id__startswith=phone_code_requests.REFERENCE_PREFIX)


class PhoneCodeRequestNoticeTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        mock.patch(PUSH).start()
        self.addCleanup(mock.patch.stopall)
        self.manager = make_user('geo-manager@example.com', is_superuser=True, full_name='Geo Manager')
        self.bystander = make_user('geo-bystander@example.com', full_name='Bystander')

    def test_managers_are_told_and_the_notice_keeps_the_reason_out(self):
        result = phone_code_requests.request_code(self.user, 'My phone was stolen near the station')
        self.assertEqual(result['status'], 'requested')
        notice = notices_for(self.manager).get()
        self.assertIn('Smart Geo', notice.message)
        self.assertNotIn('stolen', notice.message)
        self.assertEqual(notices_for(self.bystander).count(), 0)
        self.assertEqual(notices_for(self.user).count(), 0)

    def test_asking_again_does_not_notify_again(self):
        phone_code_requests.request_code(self.user, 'Lost my phone')
        phone_code_requests.request_code(self.user, 'Lost my phone again')
        self.assertEqual(notices_for(self.manager).count(), 1)

    def test_a_notice_problem_never_breaks_the_request(self):
        with mock.patch('apps.notifications.signals._notify', side_effect=RuntimeError('down')):
            result = phone_code_requests.request_code(self.user, 'Lost my phone')
        self.assertEqual(result['status'], 'requested')
