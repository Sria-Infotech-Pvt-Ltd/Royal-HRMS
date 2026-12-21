"""Salary structures: components change from an effective date, warn how many employees are affected, keep history,
and every change to a structure, a component or an allowance is written to the audit log."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll.models import (
    EmployeeSalaryConfig, PayComponent, PayrollCycle, SalaryComponent, SalaryComponentRevision, SalaryStructure,
)
from apps.payroll.services_salary_structure import effective_components, next_pay_cycle_start

LONG_AGO = datetime.date(1900, 1, 1)


def _api(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class SalaryStructureChangeTests(TestCase):
    def setUp(self):
        cache.clear()
        admin_role = make_role('structure_admin', permission_codenames=['payroll.view', 'payroll.create', 'payroll.edit', 'payroll.delete'])
        self.admin = make_user('structure-admin@test.com', role=admin_role)
        self.viewer = make_user('structure-viewer@test.com', role=make_role('structure_viewer', permission_codenames=['payroll.view']))
        self.employee = make_user('structure-employee@test.com', employee_id='STR001')
        self.structure = SalaryStructure.objects.create(name='Effective-date test structure')
        self.cycle_start = next_pay_cycle_start()

    def _component(self, name='Special Pay', order=10, is_active=True):
        component = SalaryComponent.objects.create(
            structure=self.structure, name=name, code=name.upper().replace(' ', '_'),
            component_type=SalaryComponent.TYPE_EARNING, calculation_type=SalaryComponent.CALC_FIXED,
            value=Decimal('500'), order=order, is_active=is_active,
        )
        # What the migration does for every existing component: a baseline revision in force from the start.
        SalaryComponentRevision.objects.create(component=component, effective_from=LONG_AGO, configuration={
            'code': component.code, 'name': name, 'component_type': 'earning', 'calculation_type': 'fixed',
            'value': '500', 'is_taxable': True, 'is_active': is_active, 'order': order,
        })
        return component

    def _assign_employee(self):
        return EmployeeSalaryConfig.objects.create(
            employee=self.employee, annual_ctc=Decimal('600000'), effective_from=datetime.date(2026, 1, 1),
            salary_structure=self.structure, is_active=True,
        )

    def _components_url(self, *parts):
        return '/'.join(['/api/payroll/structures', str(self.structure.pk), 'components', *[str(p) for p in parts]]) + '/'

    # ── adding a component ─────────────────────────────────────────────────────

    def test_new_component_starts_on_the_next_pay_cycle_and_is_audited(self):
        resp = _api(self.admin).post(self._components_url(), {
            'name': 'Internet', 'component_type': 'earning', 'calculation_type': 'fixed', 'value': '300', 'order': 5,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['effective_from'], self.cycle_start.isoformat())
        self.assertTrue(AuditLog.objects.filter(action='salary_component_created', module='payroll').exists())
        # Not part of the structure before it takes effect, part of it from then on.
        before = {c.name for c in effective_components(self.structure, self.cycle_start - datetime.timedelta(days=1))}
        after = {c.name for c in effective_components(self.structure, self.cycle_start)}
        self.assertNotIn('Internet', before)
        self.assertIn('Internet', after)

    def _cycle(self, start, end, status=PayrollCycle.STATUS_PAID):
        return PayrollCycle.objects.create(
            cycle_start=start, cycle_end=end, pay_date=end, status=status, created_by=self.admin,
        )

    def test_a_change_may_be_dated_inside_payroll_already_released(self):
        # August was sent to employees: the date is allowed (its payslips are frozen) and the page is told where
        # released payroll ends, to warn about it.
        self._cycle(datetime.date(2026, 8, 1), datetime.date(2026, 8, 31))
        resp = _api(self.admin).post(self._components_url(), {
            'name': 'Backdated', 'component_type': 'earning', 'calculation_type': 'fixed', 'value': '1',
            'effective_from': '2026-08-15',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertIn('Backdated', {c.name for c in effective_components(self.structure, datetime.date(2026, 8, 15))})
        detail = _api(self.admin).get(f'/api/payroll/structures/{self.structure.pk}/').data['data']
        self.assertEqual(detail['released_payroll_until'], '2026-08-31')
        self.assertEqual(detail['next_cycle_start'], self.cycle_start.isoformat())

    def test_a_change_can_start_in_a_payroll_month_not_released_yet(self):
        # August was sent to employees; September is still being processed, so a new structure can apply from 1 September.
        self._cycle(datetime.date(2026, 8, 1), datetime.date(2026, 8, 31), status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        self._cycle(datetime.date(2026, 9, 1), datetime.date(2026, 9, 30), status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        resp = _api(self.admin).post(self._components_url(), {
            'name': 'September Pay', 'component_type': 'earning', 'calculation_type': 'fixed', 'value': '300',
            'effective_from': '2026-09-01',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertIn('September Pay', {c.name for c in effective_components(self.structure, datetime.date(2026, 9, 1))})
        detail = _api(self.admin).get(f'/api/payroll/structures/{self.structure.pk}/').data['data']
        self.assertEqual(detail['released_payroll_until'], '2026-08-31')

    def test_without_released_payroll_any_date_after_the_baseline_is_allowed(self):
        resp = _api(self.admin).post(self._components_url(), {
            'name': 'Early Pay', 'component_type': 'earning', 'calculation_type': 'fixed', 'value': '1',
            'effective_from': '2025-01-01',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(_api(self.admin).post(self._components_url(), {
            'name': 'Ancient Pay', 'component_type': 'earning', 'calculation_type': 'fixed', 'value': '1',
            'effective_from': LONG_AGO.isoformat(),
        }, format='json').status_code, 400)

    # ── disabling a component ──────────────────────────────────────────────────

    def test_disabling_is_scheduled_warns_the_count_and_keeps_history(self):
        component = self._component()
        self._assign_employee()
        resp = _api(self.admin).put(self._components_url(component.pk), {'is_active': False}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['affected_employee_count'], 1)

        today = datetime.date.today()
        self.assertIn('Special Pay', {c.name for c in effective_components(self.structure, today)})
        self.assertNotIn('Special Pay', {c.name for c in effective_components(self.structure, self.cycle_start)})
        # The baseline revision (history) is untouched.
        self.assertTrue(SalaryComponentRevision.objects.filter(component=component, effective_from=LONG_AGO).exists())
        entry = AuditLog.objects.get(action='salary_component_updated')
        self.assertTrue(entry.changes['before']['is_active'])
        self.assertFalse(entry.changes['after']['is_active'])

    def test_disabling_does_not_touch_stored_employee_values(self):
        component = self._component()
        config = self._assign_employee()
        config.earnings_override = {component.code: 750}
        config.save(update_fields=['earnings_override'])
        _api(self.admin).put(self._components_url(component.pk), {'is_active': False}, format='json')
        config.refresh_from_db()
        self.assertEqual(config.earnings_override, {component.code: 750})

    def test_re_enabling_flags_a_reset_of_old_overrides(self):
        component = self._component(is_active=False)
        resp = _api(self.admin).put(self._components_url(component.pk), {'is_active': True}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        revision = SalaryComponentRevision.objects.get(component=component, effective_from=self.cycle_start)
        self.assertTrue(revision.reset_override)

    def test_deactivate_endpoint_schedules_and_audits(self):
        component = self._component()
        resp = _api(self.admin).delete(self._components_url(component.pk))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['effective_from'], self.cycle_start.isoformat())
        self.assertTrue(AuditLog.objects.filter(action='salary_component_deactivated').exists())

    # ── reordering ─────────────────────────────────────────────────────────────

    def test_reorder_applies_from_the_effective_date_and_is_audited(self):
        first = self._component('First Pay', order=10)
        second = self._component('Second Pay', order=20)
        resp = _api(self.admin).post(self._components_url('reorder'), {'component_ids': [str(second.pk), str(first.pk)]}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        names_now = [c.name for c in effective_components(self.structure, datetime.date.today())]
        names_later = [c.name for c in effective_components(self.structure, self.cycle_start)]
        self.assertEqual(names_now, ['First Pay', 'Second Pay'])
        self.assertEqual(names_later, ['Second Pay', 'First Pay'])
        self.assertTrue(AuditLog.objects.filter(action='salary_component_reordered').exists())

    def test_reorder_rejects_a_component_from_another_structure(self):
        other = SalaryStructure.objects.create(name='Another structure')
        stray = SalaryComponent.objects.create(
            structure=other, name='Stray', component_type='earning', calculation_type='fixed', value=1,
        )
        resp = _api(self.admin).post(self._components_url('reorder'), {'component_ids': [str(stray.pk)]}, format='json')
        self.assertEqual(resp.status_code, 400)

    # ── editing a component ────────────────────────────────────────────────────

    def _seeded_component(self, name='Basic', order=0):
        """A component as the seed commands create it: no revision history at all."""
        return SalaryComponent.objects.create(
            structure=self.structure, name=name, component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=Decimal('40'), order=order,
        )

    def test_a_component_can_be_edited_from_the_next_pay_cycle(self):
        # A percentage of Basic needs an active Basic in the structure (a structure without one is refused: the component
        # would always calculate to zero).
        self._seeded_component('Basic')
        component = self._component('Internet Pay')
        resp = _api(self.admin).put(self._components_url(component.pk), {
            'name': 'Broadband Pay', 'calculation_type': 'percentage_of_basic', 'value': '12.5', 'is_taxable': False,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        now = {c.name: c for c in effective_components(self.structure, datetime.date.today())}
        later = {c.name: c for c in effective_components(self.structure, self.cycle_start)}
        self.assertEqual(now['Internet Pay'].value, Decimal('500'))
        self.assertEqual(later['Broadband Pay'].calculation_type, 'percentage_of_basic')
        self.assertEqual(later['Broadband Pay'].value, Decimal('12.5'))
        self.assertFalse(later['Broadband Pay'].is_taxable)
        self.assertEqual(later['Broadband Pay'].code, component.code)

    def test_editing_a_seeded_component_keeps_it_in_payroll_until_the_change_applies(self):
        component = self._seeded_component()
        resp = _api(self.admin).put(self._components_url(component.pk), {'value': '45'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        now = {c.name: c.value for c in effective_components(self.structure, datetime.date.today())}
        later = {c.name: c.value for c in effective_components(self.structure, self.cycle_start)}
        self.assertEqual(now, {'Basic': Decimal('40')})
        self.assertEqual(later, {'Basic': Decimal('45')})

    def test_reordering_seeded_components_keeps_them_in_payroll_until_the_change_applies(self):
        basic = self._seeded_component('Basic', order=0)
        hra = self._seeded_component('HRA', order=1)
        resp = _api(self.admin).post(self._components_url('reorder'), {'component_ids': [str(hra.pk), str(basic.pk)]}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual([c.name for c in effective_components(self.structure, datetime.date.today())], ['Basic', 'HRA'])
        self.assertEqual([c.name for c in effective_components(self.structure, self.cycle_start)], ['HRA', 'Basic'])

    # ── moving an effective date ───────────────────────────────────────────────

    def _scheduled_component(self, name='Bonus Pay', effective_from=datetime.date(2026, 12, 25), value='40'):
        """A component added through the page: its only revision is the date it starts."""
        resp = _api(self.admin).post(self._components_url(), {
            'name': name, 'component_type': 'earning', 'calculation_type': 'fixed', 'value': value,
            'effective_from': effective_from.isoformat(),
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        return SalaryComponent.objects.get(structure=self.structure, name=name)

    def _dates(self, component):
        return [r.effective_from.isoformat() for r in component.revisions.order_by('effective_from')]

    def _shown(self):
        detail = _api(self.admin).get(f'/api/payroll/structures/{self.structure.pk}/').data['data']
        return {c['name']: (c['effective_from'], c['value']) for c in detail['components']}

    def test_moving_a_start_date_earlier_replaces_it(self):
        component = self._scheduled_component()
        resp = _api(self.admin).put(self._components_url(component.pk), {
            'effective_from': '2026-09-01', 'replaces_effective_from': '2026-12-25',
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self._dates(component), ['2026-09-01'])
        self.assertEqual(self._shown()['Bonus Pay'][0], '2026-09-01')
        self.assertIn('Bonus Pay', {c.name for c in effective_components(self.structure, datetime.date(2026, 9, 1))})
        entry = AuditLog.objects.filter(action='salary_component_updated').latest('created_at')
        self.assertEqual(entry.changes['replaced_changes'][0]['effective_from'], '2026-12-25')
        self.assertEqual(Decimal(entry.changes['replaced_changes'][0]['configuration']['value']), Decimal('40'))

    def test_moving_a_start_date_later_moves_it(self):
        component = self._scheduled_component(effective_from=datetime.date(2026, 9, 1))
        resp = _api(self.admin).put(self._components_url(component.pk), {
            'effective_from': '2027-01-25', 'replaces_effective_from': '2026-09-01',
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self._dates(component), ['2027-01-25'])
        self.assertNotIn('Bonus Pay', {c.name for c in effective_components(self.structure, datetime.date(2026, 12, 1))})

    def test_a_later_change_can_keep_the_current_settings_until_then(self):
        component = self._scheduled_component(effective_from=datetime.date(2026, 9, 1))
        resp = _api(self.admin).put(self._components_url(component.pk), {
            'value': '45', 'effective_from': '2027-01-25', 'replaces_effective_from': '2026-09-01',
            'keep_current_settings': True,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self._dates(component), ['2026-09-01', '2027-01-25'])
        values = {c.name: c.value for c in effective_components(self.structure, datetime.date(2026, 12, 1))}
        self.assertEqual(values['Bonus Pay'], Decimal('40'))
        self.assertEqual(self._shown()['Bonus Pay'], ('2027-01-25', '45.0000'))

    def test_an_earlier_date_replaces_every_later_change(self):
        component = self._component('Special Pay')
        _api(self.admin).put(self._components_url(component.pk), {'value': '600', 'effective_from': '2026-11-01'}, format='json')
        _api(self.admin).put(self._components_url(component.pk), {'value': '700', 'effective_from': '2027-02-01'}, format='json')
        resp = _api(self.admin).put(self._components_url(component.pk), {
            'value': '650', 'effective_from': '2026-10-01', 'replaces_effective_from': '2027-02-01',
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        # The baseline stays; the November and February changes are replaced by the October one.
        self.assertEqual(self._dates(component), [LONG_AGO.isoformat(), '2026-10-01'])
        self.assertEqual(self._shown()['Special Pay'], ('2026-10-01', '650.0000'))

    def test_an_edit_without_replace_scope_keeps_scheduled_changes(self):
        component = self._component('Special Pay')
        _api(self.admin).put(self._components_url(component.pk), {'value': '700', 'effective_from': '2027-02-01'}, format='json')
        _api(self.admin).put(self._components_url(component.pk), {'is_active': False, 'effective_from': '2026-11-01'}, format='json')
        self.assertEqual(self._dates(component), [LONG_AGO.isoformat(), '2026-11-01', '2027-02-01'])

    def test_components_the_payroll_engine_finds_by_name_cannot_be_renamed(self):
        component = self._seeded_component('Basic')
        resp = _api(self.admin).put(self._components_url(component.pk), {'name': 'Basic Salary'}, format='json')
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('cannot be renamed', resp.data['message'])
        # Its other settings can still change.
        self.assertEqual(_api(self.admin).put(self._components_url(component.pk), {'name': 'Basic', 'value': '50'}, format='json').status_code, 200)

    def test_a_component_cannot_take_another_components_name(self):
        self._component('Internet Pay')
        other = self._component('Phone Pay')
        resp = _api(self.admin).put(self._components_url(other.pk), {'name': 'internet pay'}, format='json')
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('already exists', resp.data['message'])

    def test_adding_a_component_with_a_name_already_in_use_says_so(self):
        self._component('Internet Pay')
        resp = _api(self.admin).post(self._components_url(), {
            'name': 'Internet Pay', 'component_type': 'earning', 'calculation_type': 'fixed', 'value': '300',
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('already exists', resp.data['message'])

    # ── access ─────────────────────────────────────────────────────────────────

    def test_view_only_users_cannot_change_components(self):
        component = self._component()
        client = _api(self.viewer)
        self.assertEqual(client.put(self._components_url(component.pk), {'is_active': False}, format='json').status_code, 403)
        self.assertEqual(client.post(self._components_url(), {'name': 'x'}, format='json').status_code, 403)
        self.assertEqual(client.post(self._components_url('reorder'), {'component_ids': [str(component.pk)]}, format='json').status_code, 403)


class SalaryStructureAuditTests(TestCase):
    def setUp(self):
        cache.clear()
        admin_role = make_role('structure_audit_admin', permission_codenames=['payroll.view', 'payroll.create', 'payroll.edit', 'payroll.delete'])
        self.admin = make_user('structure-audit@test.com', role=admin_role)
        self.employee = make_user('structure-audit-emp@test.com', employee_id='STR002')

    def test_creating_and_editing_a_structure_is_audited(self):
        client = _api(self.admin)
        created = client.post('/api/payroll/structures/', {'name': 'Audit structure', 'description': 'first'}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        structure_id = created.data['data']['id']
        self.assertTrue(AuditLog.objects.filter(action='salary_structure_created', object_id=structure_id).exists())

        updated = client.put(f'/api/payroll/structures/{structure_id}/', {'description': 'second'}, format='json')
        self.assertEqual(updated.status_code, 200, updated.data)
        entry = AuditLog.objects.get(action='salary_structure_updated', object_id=structure_id)
        self.assertEqual(entry.changes['before']['description'], 'first')
        self.assertEqual(entry.changes['after']['description'], 'second')

    def test_an_edit_that_changes_nothing_is_not_logged(self):
        structure = SalaryStructure.objects.create(name='Quiet structure', description='same')
        _api(self.admin).put(f'/api/payroll/structures/{structure.pk}/', {'description': 'same'}, format='json')
        self.assertFalse(AuditLog.objects.filter(action='salary_structure_updated').exists())

    def test_switching_the_default_is_audited_and_leaves_one_default(self):
        old_default = SalaryStructure.objects.filter(is_default=True).first() or SalaryStructure.objects.create(name='Old default', is_default=True)
        new = SalaryStructure.objects.create(name='New default candidate')
        resp = _api(self.admin).put(f'/api/payroll/structures/{new.pk}/', {'is_default': True}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(SalaryStructure.objects.filter(is_default=True).count(), 1)
        old_default.refresh_from_db()
        self.assertFalse(old_default.is_default)
        self.assertTrue(AuditLog.objects.filter(action='salary_structure_updated', object_id=str(new.pk)).exists())

    def test_a_structure_in_use_cannot_be_deleted(self):
        structure = SalaryStructure.objects.create(name='In-use structure')
        EmployeeSalaryConfig.objects.create(
            employee=self.employee, annual_ctc=Decimal('600000'), effective_from=datetime.date(2026, 1, 1),
            salary_structure=structure, is_active=True,
        )
        resp = _api(self.admin).delete(f'/api/payroll/structures/{structure.pk}/')
        self.assertEqual(resp.status_code, 409, resp.data)
        self.assertIn('1 employee', resp.data['message'])
        structure.refresh_from_db()
        self.assertTrue(structure.is_active)
        self.assertFalse(AuditLog.objects.filter(action='salary_structure_deleted').exists())

    def test_an_unused_structure_is_deactivated_and_audited(self):
        structure = SalaryStructure.objects.create(name='Unused structure')
        resp = _api(self.admin).delete(f'/api/payroll/structures/{structure.pk}/')
        self.assertEqual(resp.status_code, 200, resp.data)
        structure.refresh_from_db()
        self.assertFalse(structure.is_active)
        self.assertTrue(AuditLog.objects.filter(action='salary_structure_deleted', object_id=str(structure.pk)).exists())

    def test_the_default_structure_cannot_be_deleted(self):
        structure = SalaryStructure.objects.create(name='Protected default', is_default=True)
        self.assertEqual(_api(self.admin).delete(f'/api/payroll/structures/{structure.pk}/').status_code, 400)

    def test_allowance_catalogue_changes_are_audited(self):
        client = _api(self.admin)
        created = client.post('/api/payroll/allowances/', {'name': 'Gym Allowance', 'is_taxable': True}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        allowance_id = created.data['data']['id']
        self.assertTrue(AuditLog.objects.filter(action='payroll_allowance_created', object_id=allowance_id).exists())

        updated = client.put(f'/api/payroll/allowances/{allowance_id}/', {'is_active': False}, format='json')
        self.assertEqual(updated.status_code, 200, updated.data)
        entry = AuditLog.objects.get(action='payroll_allowance_updated', object_id=allowance_id)
        self.assertTrue(entry.changes['before']['is_active'])
        self.assertFalse(entry.changes['after']['is_active'])
        self.assertFalse(PayComponent.objects.get(pk=allowance_id).is_active)
