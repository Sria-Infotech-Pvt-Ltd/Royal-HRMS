"""AIRA adaptation tests: daily face-verified activation (``verified_from_ms_by_date``). All cases here are ``new (AIRA adaptation)``
except the mapping-omitted parity checks, which assert the reference behaviour is unchanged."""
from dataclasses import fields, replace

from django.test import SimpleTestCase

from .engine import calculate_daily_attendance
from .engine_test_support import AFTER_D1, D1, D2, EMP, TZ, at, calc, check_in as IN, check_out as OUT, day, ACTIVE_ALWAYS
from .types import CalculationInput, CalculationInputError

ADAPTATION_FIELDS = ('pre_verification_observed_seconds', 'first_verified_in_ms')


def worked_example_events():
    return [IN(D1, '08:50'), OUT(D1, '11:00'), IN(D1, '11:15'), OUT(D1, '13:00'), IN(D1, '14:00'), OUT(D1, '18:00')]


class WorkedExampleTests(SimpleTestCase):
    def test_worked_example(self):
        """new (AIRA adaptation): activation 09:00; 08:50 IN is before it; no fixed break is ever subtracted."""
        s = day(calc(worked_example_events(), AFTER_D1, verified_from_ms_by_date={D1: at(D1, '09:00')}))
        self.assertEqual(s.first_verified_in_ms, at(D1, '09:00'))
        self.assertEqual(s.latest_check_out_ms, at(D1, '18:00'))
        self.assertEqual(s.confirmed_presence_seconds, 27_900)  # 7h45m
        self.assertEqual(s.confirmed_break_seconds, 4_500)  # 1h15m
        self.assertEqual(s.pre_verification_observed_seconds, 600)  # 10 min
        self.assertEqual(s.first_check_in_ms, at(D1, '08:50'), 'reference meaning kept')
        self.assertEqual(s.status, 'COMPLETED_OBSERVED')
        self.assertEqual(s.review_reasons, [])

    def test_worked_example_scalar_form(self):
        """new (AIRA adaptation): scalar verified_from_ms is shorthand for {its local date: instant}."""
        s = day(calc(worked_example_events(), AFTER_D1, verified_from_ms=at(D1, '09:00')))
        self.assertEqual((s.confirmed_presence_seconds, s.pre_verification_observed_seconds), (27_900, 600))

    def test_mapping_wins_over_scalar(self):
        """new (AIRA adaptation): when both are given the mapping is used."""
        s = day(calc(worked_example_events(), AFTER_D1, verified_from_ms=at(D1, '10:00'), verified_from_ms_by_date={D1: at(D1, '09:00')}))
        self.assertEqual(s.first_verified_in_ms, at(D1, '09:00'))


class ActivationSemanticsTests(SimpleTestCase):
    def test_no_activation_for_date(self):
        """new (AIRA adaptation): empty mapping = adaptation on, date not verified; presence goes to pre-verification."""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '17:00')], AFTER_D1, verified_from_ms_by_date={}))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.pre_verification_observed_seconds, 8 * 3600)
        self.assertIsNone(s.first_verified_in_ms)
        self.assertIn('NO_DAILY_VERIFICATION', s.review_reasons)
        self.assertEqual(s.status, 'REVIEW_REQUIRED')

    def test_no_reason_without_any_presence(self):
        """new (AIRA adaptation): NO_DAILY_VERIFICATION only when there is presence on the date."""
        s = day(calc([], AFTER_D1, verified_from_ms_by_date={}))
        self.assertNotIn('NO_DAILY_VERIFICATION', s.review_reasons)
        self.assertEqual(s.status, 'NO_RECORDED_EVENTS')

    def test_mapping_for_other_date_only(self):
        """new (AIRA adaptation): an activation for D2 does not verify D1."""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1, verified_from_ms_by_date={D2: at(D2, '09:00')}))
        self.assertEqual((s.confirmed_presence_seconds, s.pre_verification_observed_seconds), (0, 3_600))

    def test_all_presence_before_activation(self):
        """new (AIRA adaptation): presence fully before activation is never confirmed and there is no first_verified_in_ms."""
        s = day(calc([IN(D1, '08:00'), OUT(D1, '08:30')], AFTER_D1, verified_from_ms_by_date={D1: at(D1, '09:00')}))
        self.assertEqual((s.confirmed_presence_seconds, s.pre_verification_observed_seconds), (0, 1_800))
        self.assertIsNone(s.first_verified_in_ms)
        self.assertNotIn('NO_DAILY_VERIFICATION', s.review_reasons)

    def test_break_starting_before_activation_is_unconfirmed(self):
        """new (AIRA adaptation): an outside interval starting before activation goes to unconfirmed_outside_seconds."""
        events = [IN(D1, '08:00'), OUT(D1, '08:30'), IN(D1, '09:30'), OUT(D1, '10:00')]
        s = day(calc(events, AFTER_D1, verified_from_ms_by_date={D1: at(D1, '09:00')}))
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertEqual(s.unconfirmed_outside_seconds, 3_600)
        self.assertEqual(s.confirmed_presence_seconds, 1_800)
        self.assertEqual(s.pre_verification_observed_seconds, 1_800)

    def test_presence_at_activation_instant_is_confirmed(self):
        """new (AIRA adaptation): presence starting exactly at the activation instant keeps its tier."""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1, verified_from_ms_by_date={D1: at(D1, '09:00')}))
        self.assertEqual((s.confirmed_presence_seconds, s.pre_verification_observed_seconds), (3_600, 0))
        self.assertEqual(s.first_verified_in_ms, at(D1, '09:00'))

    def test_open_presence_after_activation(self):
        """new (AIRA adaptation): an open presence after activation yields first_verified_in_ms; elapsed stays out of confirmed."""
        s = day(calc([IN(D1, '08:50')], at(D1, '12:00'), verified_from_ms_by_date={D1: at(D1, '09:00')}))
        self.assertEqual(s.first_verified_in_ms, at(D1, '09:00'))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.open_presence.elapsed_seconds_in_date, 3 * 3600 + 600)

    def test_unverified_tier_unaffected(self):
        """new (AIRA adaptation): only would-be-confirmed time is diverted; unverified presence keeps its tier."""
        events = [IN(D1, '08:00', validation_status='FLAGGED', validation_flags=['LOW_ACCURACY']), OUT(D1, '08:30')]
        s = day(calc(events, AFTER_D1, verified_from_ms_by_date={D1: at(D1, '09:00')}))
        self.assertEqual((s.unverified_presence_seconds, s.pre_verification_observed_seconds), (1_800, 0))

    def test_overnight_carry_over_uses_activation_of_second_date(self):
        """new (AIRA adaptation): per-date activation; D2 carried presence before D2's activation is pre-verification."""
        result = calc([IN(D1, '23:00'), OUT(D2, '02:00')], at('2026-03-12', '12:00'), dates=[D1, D2],
                      verified_from_ms_by_date={D1: at(D1, '22:00'), D2: at(D2, '01:00')})
        self.assertEqual((day(result, D1).confirmed_presence_seconds, day(result, D1).pre_verification_observed_seconds), (3_600, 0))
        self.assertEqual((day(result, D2).confirmed_presence_seconds, day(result, D2).pre_verification_observed_seconds), (3_600, 3_600))
        self.assertEqual(day(result, D2).carried_over_confirmed_seconds, 3_600)

    def test_invalid_mapping_is_an_input_error(self):
        """new (AIRA adaptation): bad keys/values raise INVALID_VERIFICATION."""
        for bad in ({'2026-13-01': 5}, {D1: 0}, {D1: 1.5}, {D1: True}):
            with self.assertRaises(CalculationInputError) as caught:
                calc([], AFTER_D1, verified_from_ms_by_date=bad)
            self.assertEqual(caught.exception.code, 'INVALID_VERIFICATION')


class MappingOmittedParityTests(SimpleTestCase):
    def test_reference_fields_identical_with_mapping_omitted(self):
        """new (AIRA adaptation): with the mapping omitted the adaptation fields are inert and every reference field is unchanged."""
        events = worked_example_events()
        plain = day(calc(events, AFTER_D1))
        self.assertEqual((plain.pre_verification_observed_seconds, plain.first_verified_in_ms), (0, None))
        # 08:50-11:00 + 11:15-13:00 + 14:00-18:00 = 130 + 105 + 240 minutes
        self.assertEqual(plain.confirmed_presence_seconds, (130 + 105 + 240) * 60)
        self.assertEqual(plain.confirmed_break_seconds, (15 + 60) * 60)

    def test_adaptation_only_changes_adaptation_governed_fields(self):
        """new (AIRA adaptation): with an activation at/before the first event, every field equals the reference run except the new ones."""
        events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:30'), OUT(D1, '17:00')]
        reference = day(calc(events, AFTER_D1))
        adapted = day(calc(events, AFTER_D1, verified_from_ms_by_date={D1: at(D1, '08:00')}))
        for item in fields(reference):
            if item.name in ADAPTATION_FIELDS:
                continue
            self.assertEqual(getattr(adapted, item.name), getattr(reference, item.name), item.name)
        self.assertEqual(adapted.first_verified_in_ms, at(D1, '08:00'))
        self.assertEqual(replace(adapted, first_verified_in_ms=None), reference)

    def test_calculate_daily_attendance_accepts_plain_input(self):
        """new (AIRA adaptation): public API smoke test without any adaptation field."""
        result = calculate_daily_attendance(CalculationInput(
            employee_uid=EMP, office_id='main', timezone=TZ, dates=[D1], calculation_as_of_ms=AFTER_D1,
            events=[IN(D1, '09:00'), OUT(D1, '10:00')], eligibility=ACTIVE_ALWAYS))
        self.assertEqual(day(result).confirmed_presence_seconds, 3_600)
