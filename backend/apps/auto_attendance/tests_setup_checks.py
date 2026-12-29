"""The server-side Smart Geo setup checklist returned with `today/`. Synthetic people only."""
from apps.auto_attendance.models import AutoPushToken
from apps.auto_attendance.services import setup_checks
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase


class SetupChecksTests(DeviceFlowBase):
    def setup_block(self):
        response = self.session.get(BASE + 'today/')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']['setup']

    def by_code(self, block):
        return {item['code']: item for item in block['checks']}

    def test_a_new_phone_is_not_ready_and_the_list_says_what_to_fix(self):
        block = self.setup_block()
        self.assertFalse(block['isReady'])
        self.assertIn(setup_checks.DEVICE_REGISTERED, block['missingRequired'])
        self.assertIn(setup_checks.DEVICE_ACTIVE, block['missingRequired'])
        self.assertTrue(all(item['hint'] for item in block['checks']))

    def test_after_enrolment_the_required_device_checks_pass(self):
        self.enroll()
        checks = self.by_code(self.setup_block())
        self.assertTrue(checks[setup_checks.DEVICE_REGISTERED]['ok'])
        self.assertTrue(checks[setup_checks.DEVICE_ACTIVE]['ok'])

    def test_a_suspended_phone_is_registered_but_not_active(self):
        from apps.auto_attendance.services import device_lifecycle
        self.enroll()
        device_lifecycle.suspend_for_session_end([self.user.pk])
        checks = self.by_code(self.setup_block())
        self.assertTrue(checks[setup_checks.DEVICE_REGISTERED]['ok'])
        self.assertFalse(checks[setup_checks.DEVICE_ACTIVE]['ok'])

    def test_optional_checks_never_block_ready(self):
        self.enroll()
        block = self.setup_block()
        optional = {item['code'] for item in block['checks'] if not item['required']}
        self.assertTrue({setup_checks.PUSH_ADDRESS_REGISTERED, setup_checks.DAILY_FACE_CHECK_DONE} <= optional)
        self.assertFalse(set(block['missingRequired']) & optional)

    def test_push_address_check_follows_the_registered_token(self):
        self.enroll()
        self.assertFalse(self.by_code(self.setup_block())[setup_checks.PUSH_ADDRESS_REGISTERED]['ok'])
        AutoPushToken.objects.create(employee=self.user, token='phone-address')
        self.assertTrue(self.by_code(self.setup_block())[setup_checks.PUSH_ADDRESS_REGISTERED]['ok'])

    def test_the_checklist_exposes_no_secrets_or_locations(self):
        self.enroll()
        AutoPushToken.objects.create(employee=self.user, token='phone-address')
        text = str(self.setup_block()).lower()
        for word in ('phone-address', 'latitude', 'longitude', 'fingerprint', 'token'):
            self.assertNotIn(word, text.replace('push_address_registered', ''))
