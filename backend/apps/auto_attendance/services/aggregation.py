"""Durable, lease-based aggregation of employee-days into AutoDailySummary.

Guarantees (mirroring the reference aggregation design):
- work is a DATABASE row written in the same transaction as the evidence, never only a queued message;
- a worker may clear work only up to the `dirty_seq` it READ (epoch fence), so a newer event is never lost;
- a lease bounds ownership, and an expired lease lets another worker take over after a crash;
- a stale worker (lease lost) cannot write: the lease is re-checked under a row lock before every write;
- recalculation is idempotent and the summary is rewritten only when its content actually changed.
"""
import dataclasses
import hashlib
import json
import logging
import uuid
from datetime import date, timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.auto_attendance.calc import calculate_daily_attendance
from apps.auto_attendance.models import AutoAggregationWork, AutoDailyAuthorization, AutoDailySummary
from apps.auto_attendance.services import rules
from apps.auto_attendance.services.aggregation_work import mark_dirty
from apps.auto_attendance.services.calc_inputs import build_input

logger = logging.getLogger(__name__)


def _ms_to_dt(value):
    from datetime import datetime, timezone as dt_timezone

    return None if value is None else datetime.fromtimestamp(value / 1000, tz=dt_timezone.utc)


def summary_fields(summary, branch_id) -> dict:
    """Map an engine DailyAttendanceSummary to AutoDailySummary columns (+ the JSON payload and its change hash)."""
    payload = dataclasses.asdict(summary)
    stable = {key: value for key, value in payload.items() if key != 'calculation_as_of_ms'}
    digest = hashlib.sha256(json.dumps(stable, sort_keys=True, default=list).encode('utf-8')).hexdigest()
    return {
        'branch_id': branch_id, 'status': summary.status, 'review_required': summary.review_required,
        'first_observed_at': _ms_to_dt(summary.first_observed_presence_ms), 'first_verified_in_at': _ms_to_dt(summary.first_verified_in_ms),
        'latest_out_at': _ms_to_dt(summary.latest_check_out_ms), 'confirmed_seconds': summary.confirmed_presence_seconds,
        'observed_seconds': summary.observed_presence_seconds + summary.pre_verification_observed_seconds,
        'unverified_seconds': summary.unverified_presence_seconds, 'outside_seconds': summary.confirmed_break_seconds,
        'result': json.loads(json.dumps(payload, default=list)), 'result_hash': digest,
        'calculation_version': summary.calculation_version,
    }


def calculate_day_result(employee_id, working_date: date):
    """Run the engine for one day. Returns (full engine result with intervals, branch_id) or None when there is nothing to calculate."""
    built = build_input(employee_id, working_date, timezone.now())
    if built is None:
        return None
    calculation_input, branch_id = built
    return calculate_daily_attendance(calculation_input), branch_id


def calculate_day(employee_id, working_date: date):
    """Run the engine for one day. Returns (engine_summary, branch_id) or None when there is nothing to calculate."""
    calculated = calculate_day_result(employee_id, working_date)
    return None if calculated is None else (calculated[0].summaries[0], calculated[1])


def _claim(owner: str):
    """Atomically take the next due, unleased work item. Returns (work_id, seq_read) or None."""
    now = timezone.now()
    with transaction.atomic():
        work = (
            AutoAggregationWork.objects.select_for_update(skip_locked=True)
            .filter(dirty_seq__gt=F('processed_seq'), next_attempt_at__lte=now)
            .filter(Q(lease_expires_at__isnull=True) | Q(lease_expires_at__lt=now))
            .order_by('next_attempt_at').first()
        )
        if work is None:
            return None
        work.lease_owner, work.lease_expires_at = owner, now + timedelta(seconds=rules.get('aggregation_lease_seconds'))
        work.save(update_fields=['lease_owner', 'lease_expires_at', 'updated_at'])
        return work.pk, work.dirty_seq


def _finish(work_id, owner: str, seq_read: int, calculated) -> bool:
    """Write the summary and advance `processed_seq` under the row lock, only if this worker still owns the lease."""
    with transaction.atomic():
        work = AutoAggregationWork.objects.select_for_update().get(pk=work_id)
        if work.lease_owner != owner or (work.lease_expires_at and work.lease_expires_at < timezone.now()):
            return False  # stale worker: someone else owns (or will own) this work
        if calculated is not None:
            summary, branch_id = calculated
            _upsert_summary(work, summary, branch_id)
        work.processed_seq = max(work.processed_seq, seq_read)
        work.lease_owner, work.lease_expires_at, work.attempts, work.last_error = '', None, 0, ''
        work.save(update_fields=['processed_seq', 'lease_owner', 'lease_expires_at', 'attempts', 'last_error', 'updated_at'])
        return True


def _upsert_summary(work, summary, branch_id) -> None:
    fields = summary_fields(summary, branch_id)
    row, created = AutoDailySummary.objects.select_for_update().get_or_create(
        employee_id=work.employee_id, working_date=work.working_date, defaults={**fields, 'calculated_at': timezone.now()},
    )
    if created or row.result_hash == fields['result_hash']:
        return  # unchanged: no needless rewrite
    for name, value in fields.items():
        setattr(row, name, value)
    row.calculated_at = timezone.now()
    row.save()


def _fail(work_id, owner: str, exc: Exception) -> None:
    with transaction.atomic():
        work = AutoAggregationWork.objects.select_for_update().get(pk=work_id)
        if work.lease_owner != owner:
            return
        work.attempts += 1
        delay = min(rules.get('backoff_base_seconds') * 2 ** (work.attempts - 1), rules.get('backoff_max_seconds'))
        work.lease_owner, work.lease_expires_at = '', None
        work.next_attempt_at = timezone.now() + timedelta(seconds=delay)
        work.last_error = type(exc).__name__[:300]  # class name only: never data from the evidence
        work.save()


def process_one(owner: str) -> str:
    """Process one due work item. Returns 'idle' | 'done' | 'stale' | 'failed'."""
    claimed = _claim(owner)
    if claimed is None:
        return 'idle'
    work_id, seq_read = claimed
    work = AutoAggregationWork.objects.get(pk=work_id)
    try:
        calculated = calculate_day(work.employee_id, work.working_date)
    except Exception as exc:  # noqa: BLE001 - recorded with backoff; the work row keeps it pending
        logger.exception('Smart Geo aggregation failed for work %s', work_id)
        _fail(work_id, owner, exc)
        return 'failed'
    return 'done' if _finish(work_id, owner, seq_read, calculated) else 'stale'


def drain(limit: int | None = None) -> dict:
    """Process due work (bounded). Safe to run concurrently and repeatedly."""
    owner = uuid.uuid4().hex
    counts = {'done': 0, 'stale': 0, 'failed': 0}
    for _ in range(limit if limit is not None else rules.get('aggregation_batch_limit')):
        outcome = process_one(owner)
        if outcome == 'idle':
            break
        counts[outcome] += 1
    return counts


def reconcile() -> dict:
    """Periodic safety net: re-queue days whose result may be stale, so lost messages never lose work.

    - ongoing/open days not recalculated for a few minutes (open presence grows with time);
    - yesterday's days once, after the day closed (day-closure sweep);
    - activations that never produced a summary.
    """
    now = timezone.now()
    today = timezone.localdate()
    queued = 0
    stale = AutoDailySummary.objects.filter(
        Q(working_date=today, calculated_at__lt=now - timedelta(minutes=rules.get('reconcile_open_day_minutes')))
        | Q(working_date=today - timedelta(days=1), status__in=['PROVISIONAL', 'INCOMPLETE'])
    ).values_list('employee_id', 'working_date')
    for employee_id, working_date in stale:
        mark_dirty(employee_id, working_date)
        queued += 1
    for auth in AutoDailyAuthorization.objects.filter(working_date__gte=today - timedelta(days=1)):
        if not AutoDailySummary.objects.filter(employee_id=auth.employee_id, working_date=auth.working_date).exists():
            mark_dirty(auth.employee_id, auth.working_date)
            queued += 1
    from apps.auto_attendance.services.geofence import sweep_all_branches

    geofence = sweep_all_branches()  # picks up geofence edits that bypassed the save signal (bulk updates) or whose sync failed
    return {'queued': queued, 'geofence': geofence, **drain()}
