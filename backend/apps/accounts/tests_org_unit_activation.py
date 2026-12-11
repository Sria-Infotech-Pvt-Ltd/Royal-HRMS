"""Deactivating an org unit (the alternative to deleting one that has history) can be undone, and both are audited."""
import datetime

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.models import AuditLog, OrgUnit, Placement, Position


class OrgUnitActivationTests(TestCase):
    def setUp(self):
        self.admin = make_user('unit-admin@test.com', employee_id='EMPUA01', is_superuser=True)
        self.plain = make_user('unit-plain@test.com', employee_id='EMPUA02')
        self.unit = OrgUnit.objects.create(name='Demo Unit')
        position = Position.objects.create(org_unit=self.unit, title='Analyst')
        Placement.objects.create(position=position, employee=self.plain, effective_from=datetime.date.today() - datetime.timedelta(days=3))
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_a_unit_that_has_had_a_holder_cannot_be_deleted_but_can_be_deactivated_and_reactivated(self):
        refused = self.client.delete(reverse('org-unit-detail', args=[self.unit.pk]))
        self.assertEqual(refused.status_code, 409)
        self.assertTrue(OrgUnit.objects.filter(pk=self.unit.pk).exists())

        off = self.client.post(reverse('org-unit-deactivate', args=[self.unit.pk]))
        self.assertEqual(off.status_code, 200)
        self.unit.refresh_from_db()
        self.assertFalse(self.unit.is_active)

        on = self.client.post(reverse('org-unit-activate', args=[self.unit.pk]))
        self.assertEqual(on.status_code, 200)
        self.unit.refresh_from_db()
        self.assertTrue(self.unit.is_active)
        self.assertTrue(on.json()['data']['is_active'])

    def test_both_changes_are_written_to_the_audit_log(self):
        self.client.post(reverse('org-unit-deactivate', args=[self.unit.pk]))
        self.client.post(reverse('org-unit-activate', args=[self.unit.pk]))
        states = [row.changes.get('is_active') for row in AuditLog.objects.filter(module='org_structure', object_id=str(self.unit.pk)).order_by('created_at')]
        self.assertEqual(states, [False, True])

    def test_someone_without_edit_rights_cannot_reactivate(self):
        self.unit.is_active = False
        self.unit.save(update_fields=['is_active'])
        self.client.force_authenticate(user=self.plain)
        response = self.client.post(reverse('org-unit-activate', args=[self.unit.pk]))
        self.assertEqual(response.status_code, 403)
        self.unit.refresh_from_db()
        self.assertFalse(self.unit.is_active)

    def test_an_unknown_unit_is_a_404(self):
        response = self.client.post(reverse('org-unit-activate', args=['00000000-0000-0000-0000-000000000000']))
        self.assertEqual(response.status_code, 404)
