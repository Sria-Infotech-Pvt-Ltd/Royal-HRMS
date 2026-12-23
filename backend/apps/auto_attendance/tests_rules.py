"""Editable Smart Geo rules: defaults, ranges, saving, audit, permission and that the code really reads them. Synthetic data only."""
import datetime
from unittest import mock

from apps.accounts.models import AuditLog
from apps.auto_attendance.models import AutoAttendanceRules
from apps.auto_attendance.services import device_tokens, employee_state, enrollment_codes, ingest_policy, live_guards, rules
from apps.auto_attendance.tests_live_admin import LiveAdminBase

URL = '/api/attendance/auto/admin/rules/'


class RulesBase(LiveAdminBase):
    def setUp(self):
        super().setUp()
        rules.clear_cache()
        self.addCleanup(rules.clear_cache)

    def put(self, changes, client=None):
        return (client or self.root).put(URL, {'rules': changes}, format='json')


class CatalogueTests(RulesBase):
    def test_every_default_passes_its_own_range(self):
        for name, rule in rules.CATALOGUE.items():
            with self.subTest(rule=name):
                if rule.kind == 'int':
                    self.assertTrue(rule.low <= rule.default <= rule.high)
                rules._check_one(name, rule, list(rule.default) if rule.kind == 'statuses' else rule.default)

    def test_with_nothing_saved_the_old_numbers_apply(self):
        self.assertEqual(ingest_policy.max_batch_events(), 50)
        self.assertEqual(ingest_policy.max_request_bytes(), 128 * 1024)
        self.assertEqual(ingest_policy.clock_skew_tolerance_ms(), 600_000)
        self.assertEqual(ingest_policy.slack_meters(200), 100.0)
        self.assertEqual(ingest_policy.slack_meters(1000), 250.0)
        self.assertEqual(device_tokens.token_lifetime_seconds(), 900)

    def test_the_old_deployment_setting_still_applies_until_something_is_saved(self):
        with self.settings(AUTO_ATTENDANCE_LIVE_ARRIVAL_WINDOW_MINUTES=7):
            self.assertEqual(rules.get('live_arrival_window_minutes'), 7)
            self.put({'live_arrival_window_minutes': 20})
            self.assertEqual(rules.get('live_arrival_window_minutes'), 20)


class ChangeTests(RulesBase):
    def test_a_saved_value_is_used_by_the_code_at_once(self):
        self.assertEqual(self.put({'max_batch_events': 10, 'device_token_minutes': 5}).status_code, 200)
        self.assertEqual(ingest_policy.max_batch_events(), 10)
        self.assertEqual(device_tokens.token_lifetime_seconds(), 300)

    def test_null_returns_a_rule_to_its_default(self):
        self.put({'max_batch_events': 10})
        data = self.put({'max_batch_events': None}).json()['data']
        row = next(r for r in data['rules'] if r['name'] == 'max_batch_events')
        self.assertEqual((row['value'], row['isChanged']), (50, False))

    def test_the_view_lists_the_allowed_choices_of_a_choice_rule_and_nothing_for_others(self):
        data = self.root.get(URL).json()['data']
        by_name = {r['name']: r for r in data['rules']}
        self.assertEqual(by_name['live_break_mode']['choices'], ['collapse', 'pairs'])
        self.assertIsNone(by_name['max_batch_events']['choices'])

    def test_change_is_audited_with_old_and_new_value(self):
        self.put({'max_batch_events': 10})
        log = AuditLog.objects.get(action='auto_attendance_rules_changed')
        self.assertEqual(log.changes, {'max_batch_events': [50, 10]})

    def test_saving_the_same_value_writes_no_audit(self):
        self.put({'max_batch_events': 50})
        self.assertFalse(AuditLog.objects.filter(action='auto_attendance_rules_changed').exists())

    def test_notice_text_is_editable_and_reaches_employees(self):
        self.put({'notice_live': 'Attendance is captured automatically once you verify your face.'})
        self.assertEqual(employee_state.official_notice('live'), 'Attendance is captured automatically once you verify your face.')
        self.assertEqual(employee_state.official_notice('shadow'), rules.CATALOGUE['notice_shadow'].default)

    def test_enrolment_window_follows_the_rules(self):
        self.put({'enrollment_max_window_hours': 48, 'enrollment_default_window_hours': 2})
        self.assertEqual((enrollment_codes.max_window_hours(), enrollment_codes.default_window_hours()), (48, 2))

    def test_payroll_lock_states_are_editable_but_paid_and_closed_stay(self):
        day = datetime.date(2026, 11, 10)
        self.assertEqual(self.put({'payroll_locking_statuses': ['paid', 'closed', 'processing']}).status_code, 200)
        self.assertEqual(rules.get('payroll_locking_statuses'), ['closed', 'paid', 'processing'])
        self.assertEqual(self.put({'payroll_locking_statuses': ['processing']}).status_code, 400)
        self.assertEqual(self.put({'payroll_locking_statuses': ['paid', 'closed', 'nonsense']}).status_code, 400)
        with mock.patch('apps.payroll.models.PayrollCycle.objects') as manager:
            live_guards.payroll_period_locked(day)
        self.assertEqual(sorted(manager.filter.call_args.kwargs['status__in']), ['closed', 'paid', 'processing'])


class RefusalTests(RulesBase):
    def test_out_of_range_values_are_refused_and_nothing_is_kept(self):
        for changes in ({'max_batch_events': 0}, {'max_batch_events': 100000}, {'max_batch_events': '10'}, {'max_batch_events': True},
                        {'max_request_kb': 4}, {'clock_skew_minutes': 600}, {'slack_radius_percent': 101}):
            with self.subTest(changes=changes):
                self.assertEqual(self.put(changes).status_code, 400)
        self.assertEqual(ingest_policy.max_batch_events(), 50)

    def test_unknown_rule_and_bad_timezone_and_short_text(self):
        for changes in ({'no_such_rule': 1}, {'default_timezone': 'Mars/Base'}, {'notice_live': 'hi'}):
            with self.subTest(changes=changes):
                self.assertEqual(self.put(changes).status_code, 400)

    def test_rules_that_contradict_each_other_are_refused_whole(self):
        response = self.put({'low_accuracy_m': 3000, 'max_accuracy_m': 1000, 'max_batch_events': 20})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(AutoAttendanceRules.objects.exclude(values={}).exists())
        self.assertEqual((ingest_policy.max_batch_events(), ingest_policy.low_accuracy_m()), (50, 500))
        self.assertEqual(self.put({'backoff_base_seconds': 600, 'backoff_max_seconds': 100}).status_code, 400)
        self.assertEqual(self.put({'max_events_per_window': 20000, 'max_events_per_day': 5000}).status_code, 400)

    def test_empty_or_unknown_top_level_body_is_refused(self):
        self.assertEqual(self.root.put(URL, {'rules': {}}, format='json').status_code, 400)
        self.assertEqual(self.root.put(URL, {'rules': {'max_batch_events': 5}, 'extra': 1}, format='json').status_code, 400)


class PermissionTests(RulesBase):
    def test_ordinary_employee_cannot_read_or_change(self):
        self.assertEqual(self.plain.get(URL).status_code, 403)
        self.assertEqual(self.put({'max_batch_events': 10}, self.plain).status_code, 403)

    def test_branch_manager_can_read_but_not_change(self):
        client = self.scoped_client(self.branch)
        with self.manage_only():
            self.assertEqual(client.get(URL).status_code, 200)
            self.assertEqual(self.put({'max_batch_events': 10}, client).status_code, 403)
        self.assertEqual(ingest_policy.max_batch_events(), 50)

    def test_read_lists_every_rule_with_its_range(self):
        data = self.root.get(URL).json()['data']['rules']
        self.assertEqual({row['name'] for row in data}, set(rules.CATALOGUE))
        row = next(r for r in data if r['name'] == 'max_batch_events')
        self.assertEqual((row['min'], row['max'], row['default'], row['group']), (1, 200, 50, 'Upload limits'))
