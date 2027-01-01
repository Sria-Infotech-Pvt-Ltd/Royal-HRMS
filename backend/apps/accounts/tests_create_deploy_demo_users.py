"""create_deploy_demo_users: creates the four logins once, links the approval chain, never changes existing users."""
import os
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import ApprovalWorkflowRule, EmployeeApprovalOverride, Placement, User
from apps.accounts.services_approval import resolve_approval_chain
from apps.branch.models import Branch, City, State

SUPER, L1, L2, EMP = 'super@example.test', 'l1@example.test', 'l2@example.test', 'emp@example.test'
PASSWORDS = {
    'DEMO_SUPERUSER_PASSWORD': 'Sx9!trongPass-1', 'DEMO_L1_PASSWORD': 'Lx9!trongPass-2',
    'DEMO_L2_PASSWORD': 'Mx9!trongPass-3', 'DEMO_EMPLOYEE_PASSWORD': 'Ex9!trongPass-4',
}


def _run():
    out = StringIO()
    with mock.patch.dict(os.environ, PASSWORDS):
        call_command(
            'create_deploy_demo_users', superuser_email=SUPER, l1_email=L1, l2_email=L2, employee_email=EMP,
            yes=True, stdout=out,
        )
    return out.getvalue()


class CreateDeployDemoUsersTests(TestCase):
    def setUp(self):
        state = State.objects.create(name='Test State')
        city = City.objects.create(state=state, name='Test City')
        Branch.objects.create(branch_code='T1', branch_name='Test Branch', address='x', state=state, city=city)

    def test_creates_four_logins_with_working_passwords(self):
        _run()
        self.assertTrue(User.objects.get(email=SUPER).is_superuser)
        for email, key in ((SUPER, 'DEMO_SUPERUSER_PASSWORD'), (L1, 'DEMO_L1_PASSWORD'),
                           (L2, 'DEMO_L2_PASSWORD'), (EMP, 'DEMO_EMPLOYEE_PASSWORD')):
            user = User.objects.get(email=email)
            self.assertTrue(user.check_password(PASSWORDS[key]))
            self.assertTrue(user.is_active)
            self.assertIsNotNone(user.account_activated_at)
            self.assertEqual(user.branch_fk.branch_code, 'T1')

    def test_approval_chain_is_l1_then_l2_for_every_workflow(self):
        with self.captureOnCommitCallbacks(execute=True):   # the reporting managers follow the org chart once it is saved
            _run()
        employee, l1, l2 = (User.objects.get(email=e) for e in (EMP, L1, L2))
        self.assertEqual(employee.reporting_manager_id, l1.pk)
        self.assertEqual(l1.reporting_manager_id, l2.pk)
        for workflow_type, _label in ApprovalWorkflowRule.WORKFLOW_CHOICES:
            self.assertEqual(resolve_approval_chain(employee, workflow_type), (l1, l2))
        self.assertEqual(
            EmployeeApprovalOverride.objects.filter(employee=employee).count(), len(ApprovalWorkflowRule.WORKFLOW_CHOICES),
        )

    def test_running_twice_changes_nothing(self):
        _run()
        before = (User.objects.count(), Placement.objects.count(), EmployeeApprovalOverride.objects.count())
        output = _run()
        self.assertEqual(before, (User.objects.count(), Placement.objects.count(), EmployeeApprovalOverride.objects.count()))
        self.assertIn('Already exists', output)

    def test_existing_user_password_is_not_changed(self):
        User.objects.create_user(email=EMP, password='Original!Pass-77', full_name='Someone')
        _run()
        self.assertTrue(User.objects.get(email=EMP).check_password('Original!Pass-77'))

    def test_passwords_are_never_printed(self):
        output = _run()
        for password in PASSWORDS.values():
            self.assertNotIn(password, output)

    def test_weak_password_is_refused(self):
        weak = dict(PASSWORDS, DEMO_L1_PASSWORD='123')
        with mock.patch.dict(os.environ, weak), self.assertRaises(CommandError):
            call_command(
                'create_deploy_demo_users', superuser_email=SUPER, l1_email=L1, l2_email=L2, employee_email=EMP,
                yes=True, stdout=StringIO(),
            )
        self.assertFalse(User.objects.filter(email=SUPER).exists())

    def test_creates_a_branch_when_none_exists(self):
        Branch.objects.all().delete()
        _run()
        self.assertEqual(User.objects.get(email=EMP).branch_fk.branch_code, 'DEMO')

    def test_all_four_can_sign_in_through_the_real_login_api(self):
        _run()
        for email, key in ((SUPER, 'DEMO_SUPERUSER_PASSWORD'), (L1, 'DEMO_L1_PASSWORD'),
                           (L2, 'DEMO_L2_PASSWORD'), (EMP, 'DEMO_EMPLOYEE_PASSWORD')):
            response = APIClient().post('/api/login/', {'email': email, 'password': PASSWORDS[key]}, format='json')
            self.assertEqual(response.status_code, 200, (email, response.content[:200]))

    def _run_with(self, **emails):
        base = dict(superuser_email=SUPER, l1_email=L1, l2_email=L2, employee_email=EMP, yes=True, stdout=StringIO())
        with mock.patch.dict(os.environ, PASSWORDS):
            call_command('create_deploy_demo_users', **{**base, **emails})

    def test_the_same_email_for_two_roles_is_refused_before_anything_is_written(self):
        with self.assertRaisesMessage(CommandError, 'must all be different'):
            self._run_with(l1_email=SUPER.upper())
        self.assertEqual(User.objects.count(), 0)

    def test_a_malformed_email_is_refused_with_its_role_named(self):
        with self.assertRaisesMessage(CommandError, 'L2 approver email "not-an-email"'):
            self._run_with(l2_email='not-an-email')
        self.assertEqual(User.objects.count(), 0)
