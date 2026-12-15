"""Alternative email: an optional contact address on the employee profile.

Same rules wherever it is set (onboarding wizard, HR edit, My Profile, Add
Employee): trimmed, max 254 characters, a valid address, not the person's own
sign-in email, and not used by anyone else in the company (as a sign-in or an
alternative email), compared case-insensitively. It is never a sign-in.
"""
from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import (
    ALTERNATE_EMAIL_INVALID_MESSAGE, ALTERNATE_EMAIL_SAME_AS_PRIMARY_MESSAGE,
    ALTERNATE_EMAIL_TOO_LONG_MESSAGE, EMAIL_ALREADY_ASSOCIATED_MESSAGE,
    AuditLog, EmployeeProfile, OnboardingFieldConfig, User, set_alternate_email,
)
from apps.accounts.tests_onboarding_face_gate import _login
from apps.accounts.tests_onboarding_requirements import Base


def _step0(client, value):
    return client.patch(reverse('onboarding-step', args=[0]), {'alternate_email': value}, format='json')


class OnboardingWizardTests(Base):
    def setUp(self):
        super().setUp()
        self.other = make_user('Taken.Primary@test.com', role=None)
        EmployeeProfile.objects.create(user=make_user('holder@test.com', role=None),
                                       alternate_email='Taken.Alt@test.com')

    def saved(self):
        self.profile.refresh_from_db()
        return self.profile.alternate_email

    def test_field_is_part_of_the_personal_step_and_optional(self):
        cfg = OnboardingFieldConfig.objects.get(field_key='alternate_email')
        self.assertEqual((cfg.step, cfg.visible, cfg.required, cfg.is_custom), (0, True, False, False))
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)            # submits without one

    def test_saved_trimmed(self):
        self.assertEqual(_step0(self.client, '  me.personal@test.com  ').status_code, 200)
        self.assertEqual(self.saved(), 'me.personal@test.com')

    def test_invalid_and_too_long_are_refused_with_field_messages(self):
        for value, message in (('not-an-email', ALTERNATE_EMAIL_INVALID_MESSAGE),
                               ('a' * 250 + '@x.com', ALTERNATE_EMAIL_TOO_LONG_MESSAGE)):
            resp = _step0(self.client, value)
            self.assertEqual(resp.status_code, 422, value)
            self.assertEqual(resp.data['message'], message)
            self.assertEqual(resp.data['data']['alternate_email'], [message])
        self.assertEqual(self.saved(), '')

    def test_own_sign_in_email_is_refused_case_insensitively(self):
        resp = _step0(self.client, 'CANDIDATE@test.com')
        self.assertEqual(resp.status_code, 422)
        self.assertEqual(resp.data['message'], ALTERNATE_EMAIL_SAME_AS_PRIMARY_MESSAGE)

    def test_another_employees_emails_are_refused_case_insensitively(self):
        for value in ('taken.primary@TEST.com', 'TAKEN.ALT@test.com'):
            resp = _step0(self.client, value)
            self.assertEqual(resp.status_code, 422, value)
            self.assertEqual(resp.data['message'], EMAIL_ALREADY_ASSOCIATED_MESSAGE)
        self.assertEqual(self.saved(), '')

    def test_clear_and_omit(self):
        _step0(self.client, 'me.personal@test.com')
        resp = self.client.patch(reverse('onboarding-step', args=[0]), {'father_name': 'Other Name'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self.saved(), 'me.personal@test.com')       # omitted -> kept
        self.assertEqual(_step0(self.client, '').status_code, 200)
        self.assertEqual(self.saved(), '')                           # explicitly cleared

    def test_kept_through_send_back_resubmission_and_approval(self):
        _step0(self.client, 'me.personal@test.com')
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)
        hr = APIClient()
        make_user('alt.hr@test.com', role=make_role('alt_hr', permission_codenames=['onboarding.approve']))
        _login(hr, 'alt.hr@test.com')
        url = reverse('onboarding-approve', args=[self.user.pk])
        self.assertEqual(hr.post(url, {'decision': 'reject', 'remarks': 'Fix it.'}, format='json').status_code, 200)
        self.assertEqual(self.saved(), 'me.personal@test.com')
        self.assertEqual(self.submit().status_code, 200)
        review = hr.get(reverse('onboarding-approvals')).data['data']
        rows = review['results'] if isinstance(review, dict) and 'results' in review else review
        self.assertIn('me.personal@test.com', str(rows))             # HR review shows it
        resp = hr.post(url, {'decision': 'approve', 'designation': 'Engineer', 'department': 'Ops'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.onboarding_status, User.ONBOARDING_COMPLETE)
        self.assertEqual(self.saved(), 'me.personal@test.com')       # the employee's profile keeps it


class ConcurrencyTests(TestCase):
    def setUp(self):
        self.a = EmployeeProfile.objects.create(user=make_user('race.a@test.com'))
        self.b = EmployeeProfile.objects.create(user=make_user('race.b@test.com'))

    def test_database_refuses_the_same_address_twice_whatever_the_case(self):
        EmployeeProfile.objects.filter(pk=self.a.pk).update(alternate_email='same@test.com')
        with self.assertRaises(IntegrityError), transaction.atomic():
            EmployeeProfile.objects.filter(pk=self.b.pk).update(alternate_email='SAME@test.com')

    def test_a_save_that_passed_its_check_before_the_other_committed_is_still_refused(self):
        # Simulate the race: the first check sees no conflict, then the other
        # profile takes the address before this save — the locked re-check
        # (or, failing that, the unique index) refuses it.
        from apps.accounts import models as account_models
        real = account_models.alternate_email_conflict
        calls = {'n': 0}

        def racing(email, user):
            calls['n'] += 1
            if calls['n'] == 1:
                EmployeeProfile.objects.filter(pk=self.a.pk).update(alternate_email='race@test.com')
                return None
            return real(email, user)

        with mock.patch.object(account_models, 'alternate_email_conflict', racing):
            with self.assertRaisesMessage(ValueError, EMAIL_ALREADY_ASSOCIATED_MESSAGE):
                set_alternate_email(self.b, 'race@test.com')
        self.b.refresh_from_db()
        self.assertEqual(self.b.alternate_email, '')

    def test_unique_index_is_the_final_backstop(self):
        EmployeeProfile.objects.filter(pk=self.a.pk).update(alternate_email='backstop@test.com')
        from apps.accounts import models as account_models
        with mock.patch.object(account_models, 'alternate_email_conflict', lambda email, user: None):
            with self.assertRaisesMessage(ValueError, EMAIL_ALREADY_ASSOCIATED_MESSAGE):
                set_alternate_email(self.b, 'Backstop@test.com')


class HrAndSelfServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        hr_role = make_role('alt_hr_edit', permission_codenames=['employees.view', 'employees.edit'])
        self.hr = make_user('alt.hr.edit@test.com', role=hr_role, branch='Alt North')
        self.far_hr = make_user('alt.hr.far@test.com', role=hr_role, branch='Alt South')
        emp_role = make_role('alt_employee', permission_codenames=['attendance.view'])
        self.emp = make_user('alt.emp@test.com', role=emp_role, branch='Alt North',
                             employee_id='ALT001', must_change_password=False)
        self.peer = make_user('alt.peer@test.com', role=emp_role, branch='Alt North', employee_id='ALT002')
        EmployeeProfile.objects.create(user=self.peer, alternate_email='peer.alt@test.com')

    def api(self, user):
        client = APIClient()
        _login(client, user.email)
        return client

    def alt(self, user=None):
        return EmployeeProfile.objects.filter(user=user or self.emp).values_list('alternate_email', flat=True).first() or ''

    def test_hr_sets_clears_and_it_is_audited_and_shown(self):
        hr = self.api(self.hr)
        url = reverse('employee-detail', args=['ALT001'])
        resp = hr.put(url, {'alternate_email': ' Emp.Personal@test.com '}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['profile']['alternate_email'], 'Emp.Personal@test.com')
        self.assertTrue(AuditLog.objects.filter(action='employee_updated', object_id=str(self.emp.pk),
                                                changes__alternate_email__to='Emp.Personal@test.com').exists())
        self.assertEqual(hr.put(url, {'alternate_email': ''}, format='json').status_code, 200)
        self.assertEqual(self.alt(), '')

    def test_hr_edit_conflicts(self):
        hr = self.api(self.hr)
        url = reverse('employee-detail', args=['ALT001'])
        for value, message in (('PEER.ALT@test.com', EMAIL_ALREADY_ASSOCIATED_MESSAGE),
                               ('alt.peer@test.com', EMAIL_ALREADY_ASSOCIATED_MESSAGE),
                               ('ALT.EMP@test.com', ALTERNATE_EMAIL_SAME_AS_PRIMARY_MESSAGE)):
            resp = hr.put(url, {'alternate_email': value}, format='json')
            self.assertEqual(resp.status_code, 400, value)
            self.assertEqual(resp.data['message'], message)

    def test_other_branch_hr_cannot_see_or_change_it(self):
        EmployeeProfile.objects.create(user=self.emp, alternate_email='private@test.com')
        far = self.api(self.far_hr)
        url = reverse('employee-detail', args=['ALT001'])
        self.assertEqual(far.get(url).status_code, 404)
        self.assertEqual(far.put(url, {'alternate_email': 'x@test.com'}, format='json').status_code, 404)
        self.assertEqual(self.alt(), 'private@test.com')

    def test_unrelated_hr_edit_keeps_it(self):
        EmployeeProfile.objects.create(user=self.emp, alternate_email='keep@test.com')
        resp = self.api(self.hr).put(reverse('employee-detail', args=['ALT001']), {'phone': '9876543210'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self.alt(), 'keep@test.com')

    def test_primary_email_change_is_checked_against_alternative_emails(self):
        hr = self.api(self.hr)
        EmployeeProfile.objects.create(user=self.emp, alternate_email='own.alt@test.com')
        url = reverse('employee-detail', args=['ALT001'])
        resp = hr.put(url, {'email': 'Peer.Alt@test.com'}, format='json')          # someone's alternative
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['message'], EMAIL_ALREADY_ASSOCIATED_MESSAGE)
        resp = hr.put(url, {'email': 'own.alt@test.com'}, format='json')           # their own alternative
        self.assertEqual(resp.status_code, 400)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.email, 'alt.emp@test.com')

    def test_employee_updates_own_in_my_profile(self):
        me = self.api(self.emp)
        resp = me.patch(reverse('my-profile'), {'alternate_email': 'mine@test.com'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self.alt(), 'mine@test.com')
        self.assertTrue(AuditLog.objects.filter(action='alternate_email_changed', object_id=str(self.emp.pk)).exists())
        self.assertEqual(me.get(reverse('my-profile')).data['data']['profile']['alternate_email'], 'mine@test.com')
        me.patch(reverse('my-profile'), {'phone': '9876543210'}, format='json')
        self.assertEqual(self.alt(), 'mine@test.com')                                # omitted -> kept
        resp = me.patch(reverse('my-profile'), {'alternate_email': 'peer.alt@TEST.com'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['message'], EMAIL_ALREADY_ASSOCIATED_MESSAGE)
        self.assertEqual(resp.data['data']['alternate_email'], [EMAIL_ALREADY_ASSOCIATED_MESSAGE])
        self.assertEqual(me.patch(reverse('my-profile'), {'alternate_email': ''}, format='json').status_code, 200)
        self.assertEqual(self.alt(), '')

    def test_my_profile_cannot_touch_someone_else(self):
        # There is no way to name another employee on this endpoint: it always
        # edits the signed-in user's own profile.
        me = self.api(self.emp)
        me.patch(reverse('my-profile'), {'alternate_email': 'mine2@test.com', 'user': str(self.peer.pk)}, format='json')
        self.assertEqual(self.alt(self.peer), 'peer.alt@test.com')

    def test_not_a_sign_in_and_not_used_for_password_reset(self):
        EmployeeProfile.objects.create(user=self.emp, alternate_email='signin.alt@test.com')
        from config.test_runner import TEST_COMPANY_CODE
        resp = APIClient().post(reverse('login'), {'company_code': TEST_COMPANY_CODE, 'email': 'signin.alt@test.com',
                                                   'password': 'TestPass123!'}, format='json')
        self.assertNotEqual(resp.status_code, 200)
        with mock.patch('apps.accounts.views.send_template_email') as sent, \
                mock.patch('apps.accounts.views.send_otp_email') as otp:
            APIClient().post(reverse('forgot-password'), {'company_code': TEST_COMPANY_CODE,
                                                          'email': 'signin.alt@test.com'}, format='json')
        self.assertNotIn('signin.alt@test.com', str(sent.call_args_list).lower())
        self.assertNotIn('signin.alt@test.com', str(otp.call_args_list).lower())


class AddEmployeeTests(TestCase):
    def setUp(self):
        cache.clear()
        from apps.accounts.models import Department
        from apps.branch.models import Branch, City, State
        state = State.objects.create(name='AltState', code='AS1')
        city = City.objects.create(name='AltCity', state=state)
        Branch.objects.create(branch_code='ALTB', branch_name='Alt Branch', state=state, city=city,
                              status=Branch.STATUS_ACTIVE)
        Department.objects.create(name='Alt Dept')
        self.role = make_role('alt_new_role', permission_codenames=['attendance.view'])
        make_user('alt.creator@test.com', role=make_role(
            'alt_creator', permission_codenames=['employees.view', 'employees.create', 'settings.edit']))
        make_user('existing.signin@test.com')
        EmployeeProfile.objects.create(user=make_user('alt.owner@test.com'), alternate_email='owned.alt@test.com')
        self.client = APIClient()
        _login(self.client, 'alt.creator@test.com')

    def create(self, **over):
        body = {'first_name': 'Nia', 'last_name': 'Rao', 'email': 'nia.rao@test.com', 'role': self.role.pk,
                'department': 'Alt Dept', 'designation': 'Engineer', 'branch': 'Alt Branch',
                'date_of_joining': '2026-12-01', **over}
        with mock.patch('apps.accounts.views.send_template_email'):
            return self.client.post(reverse('employee-list-create'), body, format='json')

    def test_created_with_alternative_email(self):
        resp = self.create(alternate_email=' Nia.Personal@test.com ')
        self.assertIn(resp.status_code, (200, 201), resp.data)
        user = User.objects.get(email='nia.rao@test.com')
        self.assertEqual(user.profile.alternate_email, 'Nia.Personal@test.com')

    def test_created_without_one(self):
        self.assertIn(self.create().status_code, (200, 201))
        user = User.objects.get(email='nia.rao@test.com')
        self.assertEqual(EmployeeProfile.objects.filter(user=user).values_list('alternate_email', flat=True).first() or '', '')

    def test_refusals_create_nothing(self):
        for over, field in (({'alternate_email': 'bad'}, 'alternate_email'),
                            ({'alternate_email': 'NIA.RAO@test.com'}, 'alternate_email'),
                            ({'alternate_email': 'Owned.Alt@test.com'}, 'alternate_email'),
                            ({'alternate_email': 'existing.signin@test.com'}, 'alternate_email'),
                            ({'email': 'owned.alt@test.com'}, 'email')):
            resp = self.create(**over)
            self.assertEqual(resp.status_code, 400, over)
            self.assertIn(field, resp.data['data'], over)
        self.assertFalse(User.objects.filter(email__iexact='nia.rao@test.com').exists())
