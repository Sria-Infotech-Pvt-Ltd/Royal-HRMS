"""LIVE bridge, mid-day exits (decision D2): the 'pairs' mode writes each confirmed break as an official OUT/IN pair. Synthetic data only."""
import datetime
from apps.attendance.models import AttendancePunch, AttendanceRecord, PunchRulesPolicy
from apps.attendance.services_attendance import break_minutes_from, _get_settings
from apps.auto_attendance.models import AutoAttendanceRules, AutoDailyAuthorization, AutoDailySummary, AutoOfficialLink
from apps.auto_attendance.services import aggregation, live_bridge, live_close, live_parity, rules
from apps.auto_attendance.tests_live_bridge import BridgeBase

BREAKS = {'live_break_mode': 'pairs'}


def save_rules(**values):
    AutoAttendanceRules.objects.update_or_create(pk=1, defaults={'values': values})
    rules.clear_cache()


class BreaksBase(BridgeBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(rules.clear_cache)
        live_bridge.write_in_punch(self.user, self.day)

    def policy(self, cap):
        PunchRulesPolicy.objects.all().delete()   # a migration ships a default "one in, one out a day" policy
        return PunchRulesPolicy.objects.create(
            name=f'cap-{cap}', policy_code=f'T-CAP-{cap}', punch_mode='multiple', max_punch_count=cap, is_default=True, is_active=True)

    def geo(self):
        return list(AttendancePunch.objects.filter(employee=self.user, source='geo').order_by('punched_at', 'created_at'))

    def times(self):
        return [(p.punch_type, timezone_local(p.punched_at)) for p in self.geo()]


def timezone_local(moment):
    from django.utils import timezone
    return timezone.localtime(moment).strftime('%H:%M')


class PairsTests(BreaksBase):
    def setUp(self):
        super().setUp()
        self.policy(10)

    def test_default_mode_still_collapses_to_one_in_and_one_out(self):
        self.assertEqual(live_close.close_day(self.user, self.day).outcome, 'WRITTEN')
        self.assertEqual(self.times(), [('IN', '08:50'), ('OUT', '18:00')])

    def test_pairs_mode_writes_every_confirmed_break_and_the_closing_out(self):
        save_rules(**BREAKS)
        result = live_close.close_day(self.user, self.day)
        self.assertEqual((result.outcome, result.reason), ('WRITTEN', ''))
        self.assertEqual(self.times(), [('IN', '08:50'), ('OUT', '11:00'), ('IN', '11:15'), ('OUT', '13:00'), ('IN', '14:00'), ('OUT', '18:00')])
        links = AutoOfficialLink.objects.filter(employee=self.user).order_by('punch__punched_at')
        self.assertEqual([(link.punch_type, link.sequence) for link in links], [('IN', 1), ('OUT', 1), ('IN', 2), ('OUT', 2), ('IN', 3), ('OUT', 3)])

    def test_the_official_day_counts_only_time_inside(self):
        save_rules(**BREAKS)
        live_close.close_day(self.user, self.day)
        record = AttendanceRecord.objects.get(employee=self.user, date=self.day)
        # 08:50-11:00 + 11:15-13:00 + 14:00-18:00 = 130 + 105 + 240 minutes, less any break the company configures
        self.assertEqual(record.total_working_minutes, 475 - break_minutes_from(_get_settings()))
        self.assertEqual(record.first_punch_in.strftime('%H:%M'), '08:50')
        self.assertEqual(record.last_punch_out.strftime('%H:%M'), '18:00')

    def test_second_run_writes_nothing_more(self):
        save_rules(**BREAKS)
        first = live_close.close_day(self.user, self.day)
        second = live_close.close_day(self.user, self.day)
        self.assertEqual((second.outcome, second.punch_id), ('ALREADY_WRITTEN', first.punch_id))
        self.assertEqual(len(self.geo()), 6)

    def test_short_exits_stay_collapsed(self):
        save_rules(**BREAKS, live_break_min_minutes=20)   # the 15-minute exit is no longer a break
        live_close.close_day(self.user, self.day)
        self.assertEqual(self.times(), [('IN', '08:50'), ('OUT', '13:00'), ('IN', '14:00'), ('OUT', '18:00')])

    def test_a_stale_summary_waits_for_the_next_pass(self):
        save_rules(**BREAKS)
        AutoDailySummary.objects.update(result_hash='0' * 64)
        result = live_close.close_day(self.user, self.day)
        self.assertEqual((result.outcome, result.reason), ('SKIPPED', 'SUMMARY_NOT_CURRENT'))
        self.assertEqual(len(self.geo()), 1)

    def test_manual_punch_still_wins(self):
        save_rules(**BREAKS)
        AttendancePunch.objects.create(employee=self.user, punch_type='OUT', punched_at=self.at(12, 0), source='web', attendance_mode='office')
        result = live_close.close_day(self.user, self.day)
        self.assertEqual((result.outcome, result.reason), ('SKIPPED', 'MANUAL_WINS'))
        self.assertEqual(len(self.geo()), 1)


class CapTests(BreaksBase):
    def test_room_for_every_pair_writes_them(self):
        save_rules(**BREAKS)
        self.policy(6)
        self.assertEqual(live_close.close_day(self.user, self.day).reason, '')
        self.assertEqual(len(self.geo()), 6)

    def test_not_enough_room_collapses_all_breaks_and_says_so(self):
        save_rules(**BREAKS)
        self.policy(5)
        result = live_close.close_day(self.user, self.day)
        self.assertEqual((result.outcome, result.reason), ('WRITTEN', 'BREAKS_COLLAPSED_PUNCH_CAP'))
        self.assertEqual(self.times(), [('IN', '08:50'), ('OUT', '18:00')])

    def test_a_cap_of_one_in_and_one_out_collapses(self):
        save_rules(**BREAKS)
        self.policy(2)
        live_close.close_day(self.user, self.day)
        self.assertEqual(self.times(), [('IN', '08:50'), ('OUT', '18:00')])


class DriftAndParityTests(BreaksBase):
    def setUp(self):
        super().setUp()
        self.policy(10)
        save_rules(**BREAKS)
        live_close.close_day(self.user, self.day)

    def test_an_unchanged_day_has_no_drift(self):
        self.assertEqual(live_close.detect_drift(self.user, self.day), 0)

    def test_a_changed_day_flags_the_break_punches_and_the_closing_out(self):
        summary = AutoDailySummary.objects.get()
        AutoDailySummary.objects.update(result={**summary.result, 'presence': {'state': 'INSIDE'}}, result_hash='f' * 64)
        flagged = live_close.detect_drift(self.user, self.day)
        notes = {(row.punch_type, row.sequence): row.drift_note for row in AutoOfficialLink.objects.all()}
        self.assertEqual(flagged, 5)  # every punch except the first IN, which still matches
        self.assertEqual(notes[('OUT', 3)], 'RETURNED_AFTER_OUT')
        self.assertEqual({notes[('OUT', 1)], notes[('IN', 2)], notes[('OUT', 2)], notes[('IN', 3)]}, {'SUMMARY_CHANGED_AFTER_WRITE'})
        self.assertEqual(len(self.geo()), 6)   # never rewritten

    def test_parity_deducts_the_outside_time_like_the_official_day(self):
        summary = AutoDailySummary.objects.get()
        authorization = AutoDailyAuthorization.objects.get()
        simulated = live_parity.simulate(summary, authorization, _get_settings())
        official = AttendanceRecord.objects.get(employee=self.user, date=self.day)
        self.assertEqual(simulated['total_working_minutes'], official.total_working_minutes)
        save_rules()   # collapse mode simulates a longer day
        self.assertGreater(live_parity.simulate(summary, authorization, _get_settings())['total_working_minutes'], official.total_working_minutes)


class RuleTests(BreaksBase):
    def test_the_mode_rule_accepts_only_known_values_and_a_sensible_minimum(self):
        self.assertEqual(rules.CATALOGUE['live_break_mode'].default, 'collapse')
        rules.update_rules(None, {'live_break_mode': 'pairs', 'live_break_min_minutes': 15})
        self.assertEqual((rules.get('live_break_mode'), rules.get('live_break_min_minutes')), ('pairs', 15))
        for changes in ({'live_break_mode': 'everything'}, {'live_break_mode': 1}, {'live_break_min_minutes': 0}, {'live_break_min_minutes': 500}):
            with self.subTest(changes=changes), self.assertRaises(Exception):
                rules.update_rules(None, changes)
