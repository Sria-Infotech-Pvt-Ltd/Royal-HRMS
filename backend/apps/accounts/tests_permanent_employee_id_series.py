"""
Permanent employees' 90-series IDs (prefix 90 + 5-digit sequence, 7 digits): a new Permanent ID continues after the highest
number any employee holds or an open hire draft has reserved, never refilling a gap, never counted from headcount, and
never reusing a deleted or historically assigned number. Other employment types keep their original numbering. Also covers
migration 0236, which moves the Permanent series onto the 90-series.
"""
from __future__ import annotations

import datetime
import importlib

from django.apps import apps as global_apps
from django.test import TestCase

from apps.accounts.factories import make_user
from apps.accounts.models import EmployeeCodeSeries, EmployeeIdSeriesExhausted, HireAction, OrgUnit, Position

PAYROLL_SHEET_IDS = ('9000024', '9000026', '9000037', '9000050', '9000070', '9000071')


def _set_series(employment_type: str, range_start: int, range_end: int, next_sequence: int) -> EmployeeCodeSeries:
    series, _ = EmployeeCodeSeries.objects.update_or_create(
        employment_type=employment_type,
        defaults={'range_start': range_start, 'range_end': range_end, 'next_sequence': next_sequence},
    )
    return series


def _generate() -> str:
    return EmployeeCodeSeries.generate_employee_id_for_type('Permanent')


class PermanentSeriesGenerationTests(TestCase):
    def setUp(self):
        # Deliberately behind the payroll sheet, as if the counter had never been moved: the series must still continue
        # after the highest number held rather than issue 9000001 or refill a gap.
        self.series = _set_series('Permanent', 9000000, 9099999, 9000001)
        for index, employee_id in enumerate(PAYROLL_SHEET_IDS):
            make_user(f'sheet-{index}@test.com', employee_type='Permanent', employee_id=employee_id)

    def test_continues_after_the_payroll_sheet_and_keeps_its_gaps(self):
        self.assertEqual([_generate() for _ in range(4)], ['9000072', '9000073', '9000074', '9000075'])

    def test_is_not_based_on_employee_count(self):
        make_user('legacy-permanent@test.com', employee_type='Permanent', employee_id='10000001')
        self.assertEqual(_generate(), '9000072')

    def test_higher_number_held_by_an_inactive_employee_is_respected(self):
        make_user('left@test.com', employee_type='Permanent', employee_id='9000090', is_active=False)
        self.assertEqual(_generate(), '9000091')

    def test_higher_number_held_under_another_employment_type_is_respected(self):
        make_user('converted@test.com', employee_type='Contract', employee_id='9000085')
        self.assertEqual(_generate(), '9000086')

    def test_higher_number_reserved_by_an_open_hire_draft_is_respected(self):
        position = Position.objects.create(org_unit=OrgUnit.objects.create(name='Ops'), title='Analyst', grade='L1')
        HireAction.objects.create(
            reason=HireAction.REASON_NEW_POSITION, effective_from=datetime.date.today(), position=position,
            employment_type='Permanent', reserved_employee_id='9000095',
        )
        self.assertEqual(_generate(), '9000096')

    def test_deleted_employees_number_is_not_reused(self):
        first = _generate()
        make_user('hired-then-deleted@test.com', employee_type='Permanent', employee_id=first).delete()
        self.assertEqual(first, '9000072')
        self.assertEqual(_generate(), '9000073')

    def test_numbers_outside_the_90_series_are_ignored(self):
        make_user('other-series@test.com', employee_type='Contract', employee_id='20000500')
        make_user('eight-digit@test.com', employee_type='Permanent', employee_id='90000999')
        self.assertEqual(_generate(), '9000072')

    def test_exhausted_series_raises(self):
        make_user('last@test.com', employee_type='Permanent', employee_id='9099999')
        with self.assertRaises(EmployeeIdSeriesExhausted):
            _generate()


class OtherEmploymentTypesUnchangedTests(TestCase):
    def test_contract_still_issues_from_its_own_counter(self):
        # The original behaviour: issue next_sequence, skipping only numbers someone already holds.
        _set_series('Contract', 20000000, 29999999, 20000001)
        make_user('contract-high@test.com', employee_type='Contract', employee_id='20000050')
        make_user('contract-next@test.com', employee_type='Contract', employee_id='20000001')
        self.assertEqual(EmployeeCodeSeries.generate_employee_id_for_type('Contract'), '20000002')

    def test_manual_number_does_not_move_a_non_strict_series(self):
        series = _set_series('Intern', 50000000, 59999999, 50000001)
        EmployeeCodeSeries.advance_past_manual_id('50000400')
        series.refresh_from_db()
        self.assertEqual(series.next_sequence, 50000001)


class PermanentSeriesMigrationTests(TestCase):
    migration = importlib.import_module('apps.accounts.migrations.0236_permanent_employee_id_90_series')

    def _run(self):
        self.migration.configure_forward(global_apps, None)
        return EmployeeCodeSeries.objects.get(employment_type='Permanent')

    def test_moves_permanent_to_the_90_series_starting_after_the_payroll_sheet(self):
        _set_series('Permanent', 10000000, 19999999, 10000051)
        make_user('legacy@test.com', employee_type='Permanent', employee_id='10000050')
        series = self._run()
        self.assertEqual((series.range_start, series.range_end, series.next_sequence), (9000000, 9099999, 9000072))

    def test_starts_after_a_higher_90_series_number_already_held(self):
        _set_series('Permanent', 10000000, 19999999, 10000051)
        make_user('already-high@test.com', employee_type='Permanent', employee_id='9000100')
        self.assertEqual(self._run().next_sequence, 9000101)

    def test_rerun_never_moves_the_counter_back(self):
        _set_series('Permanent', 9000000, 9099999, 9000090)
        self.assertEqual(self._run().next_sequence, 9000090)

    def test_other_employment_types_untouched(self):
        contract = _set_series('Contract', 20000000, 29999999, 20000042)
        self._run()
        contract.refresh_from_db()
        self.assertEqual((contract.range_start, contract.range_end, contract.next_sequence), (20000000, 29999999, 20000042))

    def test_reverse_restores_the_8_digit_range(self):
        _set_series('Permanent', 9000000, 9099999, 9000072)
        make_user('legacy2@test.com', employee_type='Permanent', employee_id='10000050')
        self.migration.configure_reverse(global_apps, None)
        series = EmployeeCodeSeries.objects.get(employment_type='Permanent')
        self.assertEqual((series.range_start, series.range_end, series.next_sequence), (10000000, 19999999, 10000051))
