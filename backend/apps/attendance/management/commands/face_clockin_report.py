"""
Read-only report on how hard face clock-in/out currently is, and which
employees' registered face references are marginal.

Two data sources, because neither alone answers "why so many tries":
  * FaceCaptureTelemetry    - client-side sessions: tries, time, which gate failed, device/FPS.
  * FaceVerificationAttempt - server-side match attempts: distance distribution per employee.

Employees are listed by employee_id only (no names/emails) - the output is
meant to be pasted into tickets and chats.

Usage:
    python manage.py face_clockin_report
    python manage.py face_clockin_report --days 14 --weak-median 0.50
"""
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median

from django.core.management.base import BaseCommand
from django.db.models import Count
from django.utils import timezone

TARGET_FIRST_TRY_RATE = 0.90
TARGET_MEDIAN_SECONDS = 10


def _pct(part: int, whole: int) -> str:
    return f'{(100.0 * part / whole):.1f}%' if whole else 'n/a'


class Command(BaseCommand):
    help = 'Read-only report: face clock-in effort (tries/time/gates) and weak face registrations.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=30, help='Look-back window in days (default 30).')
        parser.add_argument(
            '--weak-median', type=float, default=0.50,
            help='Flag an employee when their median genuine-match distance is at or above this '
                 '(default 0.50; the hard threshold is 0.60).',
        )
        parser.add_argument('--min-attempts', type=int, default=3,
                            help='Minimum matched attempts before judging an employee (default 3).')

    def handle(self, *args, **options):
        from apps.attendance.models import FaceCaptureTelemetry, FaceVerificationAttempt

        since = timezone.now() - timedelta(days=options['days'])
        self.stdout.write(f'  Window: last {options["days"]} day(s)')
        self._telemetry_section(FaceCaptureTelemetry, since)
        self._attempts_section(FaceVerificationAttempt, since, options['weak_median'], options['min_attempts'])
        from apps.attendance.management.commands._face_report_upgrade import upgrade_section

        upgrade_section(self.stdout.write, since)
        from apps.attendance.management.commands._face_report_server import server_check_section

        server_check_section(self.stdout.write, since)

    # -- client-side sessions ------------------------------------------------
    def _telemetry_section(self, model, since):
        rows = list(model.objects.filter(purpose='verify', created_at__gte=since))
        self.stdout.write('\n  [Client telemetry: punch verification sessions]')
        if not rows:
            self.stdout.write('    No telemetry yet - it fills in once the capture flow reports sessions.')
            return

        captured = [r for r in rows if r.outcome == 'captured']
        first_try = [r for r in captured if r.manual_retries == 0 and r.auto_resumes == 0]
        durations = [r.duration_ms / 1000 for r in captured]
        fps = [r.avg_fps for r in rows if r.avg_fps]

        self.stdout.write(f'    Sessions:                {len(rows)}')
        self.stdout.write(f'    Ended in a capture:      {len(captured)} ({_pct(len(captured), len(rows))})')
        rate = len(first_try) / len(captured) if captured else 0
        self.stdout.write(
            f'    First-try success:       {_pct(len(first_try), len(captured))} of captures '
            f'(target >= {TARGET_FIRST_TRY_RATE:.0%}) {"OK" if rate >= TARGET_FIRST_TRY_RATE else "BELOW TARGET"}'
        )
        three_plus = [r for r in captured if (r.manual_retries + r.auto_resumes) >= 2]
        self.stdout.write(f'    Needed 3+ tries:         {_pct(len(three_plus), len(captured))} (target < 2%)')
        if durations:
            med = median(durations)
            self.stdout.write(
                f'    Median time to capture:  {med:.1f}s (target <= {TARGET_MEDIAN_SECONDS}s) '
                f'{"OK" if med <= TARGET_MEDIAN_SECONDS else "ABOVE TARGET"}'
            )
        if fps:
            self.stdout.write(
                f'    Detection FPS:           median {median(fps):.1f}, '
                f'{_pct(sum(1 for f in fps if f < 8), len(fps))} of sessions under 8 fps'
            )

        backends = Counter(r.tf_backend or 'unknown' for r in rows)
        self.stdout.write('    TF backend:              ' + ', '.join(f'{k}={v}' for k, v in backends.most_common()))

        reasons: Counter = Counter()
        sessions_hit: Counter = Counter()
        signals: Counter = Counter()
        for r in rows:
            d = r.details if isinstance(r.details, dict) else {}
            for key, count in (d.get('failure_reasons') or {}).items():
                if isinstance(count, int) and count > 0:
                    reasons[key] += count
                    sessions_hit[key] += 1
            for key in ('liveness_timeouts', 'blink_seen', 'turn_seen'):
                if isinstance(d.get(key), int):
                    signals[key] += d[key]
        if reasons:
            # Frame counts rank the causes; one failing session can reject up to a dozen frames, so the share of
            # SESSIONS each cause touched is printed alongside.
            self.stdout.write('    What blocked captures (rejected frames | sessions it happened in):')
            for key, count in reasons.most_common(10):
                self.stdout.write(f'      - {key}: {count} frames | {sessions_hit[key]} sessions ({_pct(sessions_hit[key], len(rows))})')
        if signals:
            # blink_seen / turn_seen are counted ONLY when a liveness window timed out (what the person had managed
            # before time ran out) - they are not a count of successful liveness checks.
            self.stdout.write(
                f'    Liveness timeouts: {signals["liveness_timeouts"]} '
                f'(of those, a blink had been seen in {signals["blink_seen"]}, a head turn in {signals["turn_seen"]})'
            )

        self._model_loading_lines(rows)
        self._capture_gate_lines(rows)
        from apps.attendance.management.commands._face_report_distance import distance_section

        distance_section(self.stdout.write, rows, since)

        by_device: defaultdict = defaultdict(lambda: [0, 0])
        for r in captured:
            ua = r.user_agent or ''
            family = ('Android' if 'Android' in ua else 'iPhone/iPad' if ('iPhone' in ua or 'iPad' in ua)
                      else 'Windows' if 'Windows' in ua else 'Mac' if 'Macintosh' in ua else 'Other')
            by_device[family][0] += 1
            if r.manual_retries == 0 and r.auto_resumes == 0:
                by_device[family][1] += 1
        if by_device:
            self.stdout.write('    First-try success by platform:')
            for family, (total, ok) in sorted(by_device.items(), key=lambda kv: -kv[1][0]):
                self.stdout.write(f'      - {family}: {_pct(ok, total)} of {total}')

    def _model_loading_lines(self, rows):
        """How long sessions waited for the face models (details.models_wait_ms) and whether the files came from the
        browser cache (details.models_cache): the before/after measure of the model-loading speed work. Sessions
        recorded before that telemetry existed simply have no value and are left out."""
        waits = sorted(
            r.details['models_wait_ms'] for r in rows
            if isinstance(r.details, dict) and isinstance(r.details.get('models_wait_ms'), (int, float))
        )
        if not waits:
            return
        p90 = waits[min(len(waits) - 1, int(round(0.9 * (len(waits) - 1))))]
        ready = sum(1 for w in waits if w <= 100)
        self.stdout.write(
            f'    Waiting for face models: median {median(waits) / 1000:.1f}s, 90th percentile {p90 / 1000:.1f}s; '
            f'already loaded (<= 0.1s) in {_pct(ready, len(waits))} of {len(waits)} sessions'
        )
        cache = Counter(
            str(r.details.get('models_cache')) for r in rows
            if isinstance(r.details, dict) and r.details.get('models_cache')
        )
        if cache:
            self.stdout.write('    Model files from browser cache: ' + ', '.join(f'{k}={v}' for k, v in cache.most_common()))
        switches = Counter()
        for r in rows:
            d = r.details if isinstance(r.details, dict) else {}
            if d.get('loader_v2') is True:
                switches['loader_v2_on'] += 1
            if d.get('detector_input_160') is True:
                switches['cheaper_preview_detector'] += 1
        if switches:
            self.stdout.write('    Loader / detector: ' + ', '.join(f'{k}={v}' for k, v in sorted(switches.items())))

    def _capture_gate_lines(self, rows):
        """Phase 1 capture changes: the detector-confidence spread of judged still frames (details.gate_scores - picks
        NEXT_PUBLIC_FACE_VERIFY_MIN_DETECTION), the bar each session used, and the "look straight" pause outcome."""
        summaries = [
            r.details['gate_scores'] for r in rows
            if isinstance(r.details, dict) and isinstance(r.details.get('gate_scores'), dict)
        ]
        totals = Counter()
        medians = []
        for summary in summaries:
            for key in ('n', 'det_ge_060', 'det_ge_070', 'det_ge_080'):
                if isinstance(summary.get(key), int):
                    totals[key] += summary[key]
            if isinstance(summary.get('det_p50'), (int, float)):
                medians.append(summary['det_p50'])
        if totals['n']:
            self.stdout.write(
                f'    Capture gate scores ({totals["n"]} judged frames, {len(summaries)} sessions): '
                f'median session detector score {median(medians):.2f}; frames that would pass at '
                f'0.60={_pct(totals["det_ge_060"], totals["n"])}, 0.70={_pct(totals["det_ge_070"], totals["n"])}, '
                f'0.80={_pct(totals["det_ge_080"], totals["n"])}'
            )
        bars = Counter(
            str(r.details.get('min_detection_score')) for r in rows
            if isinstance(r.details, dict) and isinstance(r.details.get('min_detection_score'), (int, float))
        )
        if bars:
            self.stdout.write('    Punch detection bar in use: ' + ', '.join(f'{k}={v}' for k, v in sorted(bars.items())))
        settle = Counter(
            r.details.get('pose_settle') for r in rows
            if isinstance(r.details, dict) and r.details.get('pose_settle') in ('settled', 'timed_out')
        )
        settle_ms = [
            r.details['pose_settle_ms'] for r in rows
            if isinstance(r.details, dict) and isinstance(r.details.get('pose_settle_ms'), (int, float))
        ]
        if settle:
            line = f'    "Look straight" pause: settled={settle["settled"]}, timed out={settle["timed_out"]}'
            if settle_ms:
                line += f', median {median(settle_ms) / 1000:.1f}s'
            self.stdout.write(line)

    # -- server-side matches -------------------------------------------------
    def _attempts_section(self, model, since, weak_median, min_attempts):
        attempts = model.objects.filter(created_at__gte=since)
        self.stdout.write('\n  [Server-side match attempts]')
        total = attempts.count()
        if not total:
            self.stdout.write('    No attempts in this window.')
            return

        matched = attempts.filter(is_match=True).count()
        self.stdout.write(f'    Attempts: {total}, matched: {matched} ({_pct(matched, total)})')
        reasons = (
            attempts.filter(is_match=False).values('rejection_reason')
            .annotate(n=Count('id')).order_by('-n')
        )
        for row in reasons:
            self.stdout.write(f'      - rejected "{row["rejection_reason"] or "mismatch"}": {row["n"]}')

        per_employee: defaultdict = defaultdict(list)
        low_conf: Counter = Counter()
        failed: Counter = Counter()
        for emp_id, ok, dist, reason in attempts.values_list(
            'employee__employee_id', 'is_match', 'distance', 'rejection_reason',
        ):
            key = emp_id or 'unknown'
            if ok and dist is not None:
                per_employee[key].append(dist)
            if not ok:
                failed[key] += 1
            if reason == 'low_confidence_pending':
                low_conf[key] += 1

        weak = []
        for emp, dists in per_employee.items():
            if len(dists) < min_attempts:
                continue
            med = median(dists)
            if med >= weak_median or low_conf[emp] > 0:
                weak.append((emp, med, max(dists), len(dists), low_conf[emp], failed[emp]))
        weak.sort(key=lambda r: (-r[4], -r[1]))

        self.stdout.write(
            f'\n  [Weak face references] employees with median matched distance >= {weak_median} '
            f'(hard limit 0.60) or any 0.55-0.60 rejection: {len(weak)}'
        )
        self.stdout.write('    These are the only employees who should be asked to re-register.')
        for emp, med, worst, n, lc, fails in weak[:100]:
            self.stdout.write(
                f'      - {emp}: median={med:.3f} worst={worst:.3f} matched={n} '
                f'low_conf_rejects={lc} failed_total={fails}'
            )
        if len(weak) > 100:
            self.stdout.write(f'      ... and {len(weak) - 100} more')

        capped = attempts.filter(rejection_reason='attempt_cap_exceeded').values('employee').distinct().count()
        self.stdout.write(f'\n  Employees who hit the failed-attempt lockout in this window: {capped}')
