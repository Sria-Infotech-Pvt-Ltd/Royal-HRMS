"""HR and team-manager seats start with working permissions instead of nothing."""
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from apps.accounts.factories import make_user
from apps.accounts.models import OrgUnit, Position, PositionPermission
from apps.accounts.services_access_guards import SENSITIVE_PERMISSIONS
from apps.accounts.services_default_seat_permissions import HR_PERMISSIONS, MANAGER_PERMISSIONS, apply_default_permissions
from apps.accounts.services_placement import assign_position
from core.permissions import has_perm


def codenames(position):
    return set(PositionPermission.objects.filter(position=position).values_list('permission__codename', flat=True))


class DefaultSeatPermissionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.hr_unit = OrgUnit.objects.create(name='HR Operations')
        self.tech_unit = OrgUnit.objects.create(name='Application Development')

    def test_defaults_never_include_money_settings_or_oversight_powers(self):
        self.assertFalse((HR_PERMISSIONS | MANAGER_PERMISSIONS) & SENSITIVE_PERMISSIONS)

    def test_an_hr_seat_gets_the_hr_set(self):
        seat = Position.objects.create(org_unit=self.hr_unit, title='Lead — HR Operations', grade='L4')
        apply_default_permissions(seat)
        self.assertEqual(codenames(seat), set(HR_PERMISSIONS))
        self.assertIn('leave.approve', codenames(seat))
        self.assertIn('onboarding.approve', codenames(seat))
        self.assertNotIn('payroll.approve', codenames(seat))

    def test_a_team_manager_seat_gets_the_manager_set(self):
        seat = Position.objects.create(org_unit=self.tech_unit, title='Team Lead', grade='L3', can_manage_team=True)
        apply_default_permissions(seat)
        self.assertEqual(codenames(seat), set(MANAGER_PERMISSIONS))

    def test_an_ordinary_seat_gets_nothing(self):
        seat = Position.objects.create(org_unit=self.tech_unit, title='Developer', grade='L2')
        self.assertFalse(apply_default_permissions(seat))
        self.assertEqual(codenames(seat), set())

    def test_a_seat_that_already_has_permissions_is_never_changed(self):
        seat = Position.objects.create(org_unit=self.tech_unit, title='Lead', grade='L3')
        PositionPermission.objects.create(position=seat, permission_id=self._permission('attendance.view'))
        seat.can_manage_team = True
        seat.save()
        self.assertFalse(apply_default_permissions(seat))
        self.assertEqual(codenames(seat), {'attendance.view'})

    def test_the_person_in_an_hr_seat_can_approve_leave(self):
        seat = Position.objects.create(org_unit=self.hr_unit, title='HR Operations Specialist', grade='L2')
        apply_default_permissions(seat)
        user = make_user('hr.default@example.com', employee_id='HD01')
        assign_position(user, seat, effective_from=user.date_joined.date(), created_by=user)
        cache.clear()
        self.assertTrue(has_perm(user, 'leave.approve'))
        self.assertFalse(has_perm(user, 'payroll.approve'))

    def test_the_command_fills_existing_empty_seats_and_reports_without_apply(self):
        seat = Position.objects.create(org_unit=self.tech_unit, title='Head', grade='L5')
        Position.objects.filter(pk=seat.pk).update(can_manage_team=True)
        call_command('apply_default_seat_permissions', stdout=_Sink())
        self.assertEqual(codenames(seat), set())
        call_command('apply_default_seat_permissions', '--apply', stdout=_Sink())
        self.assertEqual(codenames(seat), set(MANAGER_PERMISSIONS))

    @staticmethod
    def _permission(codename):
        from apps.accounts.models import Permission
        return Permission.objects.get(codename=codename).pk


class _Sink:
    def write(self, *_):
        pass

    def flush(self):
        pass


class SeatCreatedThroughTheScreenTests(TestCase):
    def test_an_hr_seat_created_through_the_api_starts_with_the_hr_set(self):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(make_user('seat.admin@example.com', is_superuser=True))
        unit = OrgUnit.objects.create(name='Human Resources')
        response = client.post('/api/org-structure/positions/', {'org_unit': str(unit.pk), 'title': 'HR Desk Lead', 'grade': 'L3'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        seat = Position.objects.get(title='HR Desk Lead')
        self.assertEqual(codenames(seat), set(HR_PERMISSIONS))
