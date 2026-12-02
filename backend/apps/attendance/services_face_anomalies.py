"""
Punch patterns HR should look at (plan Phase 4) - instead of an employee silently retrying, or someone quietly
punching for a colleague. Read-only; nothing is blocked here.

Per employee, over the last `days`:
  * repeated_refusals - REFUSALS_TO_FLAG or more refused face checks;
  * lockouts          - hit the failed-attempt lockout at least once;
  * borderline        - BORDERLINE_TO_FLAG or more refusals in the 0.55-0.60 "too close to call" band;
  * new_device        - punched from a browser/OS combination not seen for them in the NEW_DEVICE_LOOKBACK_DAYS before;
  * location_jump     - two consecutive punches whose locations would need travel faster than MAX_PLAUSIBLE_KMH
                        (and more than MIN_JUMP_KM apart, so GPS noise never counts).

Scope: the same Face ID review scope as registrations (services_face_approval.scope_q - assigned HR, else same-branch
approvers, superuser everything, never yourself), applied to the attempts and punches themselves.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.attendance.models import AttendancePunch, FaceVerificationAttempt
from apps.attendance.services_face_approval import scope_q

REFUSALS_TO_FLAG = 5
BORDERLINE_TO_FLAG = 2
NEW_DEVICE_LOOKBACK_DAYS = 60
MAX_PLAUSIBLE_KMH = 150.0
MIN_JUMP_KM = 20.0


def _km_between(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (float(a.latitude), float(a.longitude), float(b.latitude), float(b.longitude)))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def _attempt_flags(reviewer, since, flags: dict) -> None:
    rows = (
        FaceVerificationAttempt.objects.filter(scope_q(reviewer), created_at__gte=since, is_match=False)
        .values('employee_id')
        .annotate(
            refusals=Count('id'),
            lockouts=Count('id', filter=Q(rejection_reason=FaceVerificationAttempt.REJECTION_CAP)),
            borderline=Count('id', filter=Q(rejection_reason=FaceVerificationAttempt.REJECTION_LOW_CONFIDENCE_PENDING)),
        )
    )
    for row in rows:
        employee_flags = flags[row['employee_id']]
        if row['refusals'] >= REFUSALS_TO_FLAG:
            employee_flags['repeated_refusals'] = row['refusals']
        if row['lockouts']:
            employee_flags['lockouts'] = row['lockouts']
        if row['borderline'] >= BORDERLINE_TO_FLAG:
            employee_flags['borderline'] = row['borderline']


def _punch_flags(reviewer, since, flags: dict) -> None:
    punches = list(
        AttendancePunch.objects.filter(scope_q(reviewer), punched_at__gte=since)
        .exclude(source=AttendancePunch.SOURCE_MANUAL)
        .order_by('employee_id', 'punched_at')
        .only('employee_id', 'punched_at', 'latitude', 'longitude', 'browser', 'operating_system')
    )
    by_employee = defaultdict(list)
    for punch in punches:
        by_employee[punch.employee_id].append(punch)
    history_start = since - timedelta(days=NEW_DEVICE_LOOKBACK_DAYS)
    for employee_id, rows in by_employee.items():
        known = set(
            AttendancePunch.objects.filter(employee_id=employee_id, punched_at__gte=history_start, punched_at__lt=since)
            .values_list('browser', 'operating_system').distinct()
        )
        if known:
            new = {(p.browser, p.operating_system) for p in rows if p.browser or p.operating_system} - known
            if new:
                flags[employee_id]['new_device'] = len(new)
        jumps = 0
        located = [p for p in rows if p.latitude is not None and p.longitude is not None]
        for before, after in zip(located, located[1:]):
            km = _km_between(before, after)
            hours = max((after.punched_at - before.punched_at).total_seconds() / 3600, 1 / 60)
            if km > MIN_JUMP_KM and km / hours > MAX_PLAUSIBLE_KMH:
                jumps += 1
        if jumps:
            flags[employee_id]['location_jump'] = jumps


def face_anomalies(reviewer, days: int = 7) -> list[dict]:
    """Flagged employees in the reviewer's scope, most flags first. Each row: employee_id (uuid) + flag counts."""
    since = timezone.now() - timedelta(days=max(1, min(days, 90)))
    flags: dict = defaultdict(dict)
    _attempt_flags(reviewer, since, flags)
    _punch_flags(reviewer, since, flags)
    rows = [{'employee': employee_id, 'flags': found} for employee_id, found in flags.items() if found]
    rows.sort(key=lambda row: (-len(row['flags']), -sum(row['flags'].values())))
    return rows
