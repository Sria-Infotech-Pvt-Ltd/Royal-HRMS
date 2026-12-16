"""
"[Server face check]" lines for `face_clockin_report` (plan Phase 3): how the server's own check of the face picture
went in this window - status counts, the two distances, time per check, and how many punches 'enforce' would have
refused at the current limits. This is the evidence for moving FACE_SERVER_CROP_CHECK from record to enforce and for
setting FACE_SERVER_CROP_MAX_CLIENT_DISTANCE. Numbers only. Leading underscore: not a command.
"""
from __future__ import annotations

from collections import Counter
from statistics import median

from django.conf import settings


def _percentile(sorted_values: list, fraction: float) -> float:
    index = min(len(sorted_values) - 1, max(0, round(fraction * (len(sorted_values) - 1))))
    return sorted_values[index]


def server_check_section(write, since) -> None:
    from apps.attendance.models import FaceVerificationAttempt

    rows = list(FaceVerificationAttempt.objects.filter(created_at__gte=since).exclude(server_check_status='').values_list(
        'server_check_status', 'server_client_distance', 'server_reference_distance', 'server_check_ms', 'rejection_reason',
    ))
    if not rows:
        return
    write('\n  [Server face check]')
    statuses = Counter(row[0] for row in rows)
    write(f'    Checks: {len(rows)} - ' + ', '.join(f'{status}={count}' for status, count in statuses.most_common()))
    client = sorted(row[1] for row in rows if row[1] is not None)
    reference = sorted(row[2] for row in rows if row[2] is not None)
    timing = sorted(row[3] for row in rows if row[3] is not None)
    if client:
        write(f'    Picture vs browser descriptor: median {median(client):.3f}, p95 {_percentile(client, 0.95):.3f}, max {client[-1]:.3f}')
    if reference:
        write(f'    Picture vs references: median {median(reference):.3f}, p95 {_percentile(reference, 0.95):.3f}')
    if timing:
        write(f'    Time per check: median {median(timing):.0f} ms, p95 {_percentile(timing, 0.95):.0f} ms')
    max_client = float(getattr(settings, 'FACE_SERVER_CROP_MAX_CLIENT_DISTANCE', 0.45))
    max_reference = float(getattr(settings, 'FACE_SERVER_CROP_MAX_REFERENCE_DISTANCE', 0.60))
    would_refuse = sum(
        1 for status, client_d, reference_d, _ms, _reason in rows
        if status != 'no_notice'  # skipped until the v3 notice is agreed: enforce never refuses those
        and (status != 'ok' or client_d is None or reference_d is None or client_d > max_client or reference_d > max_reference)
    )
    refused = sum(1 for row in rows if row[4] == FaceVerificationAttempt.REJECTION_SERVER_CHECK)
    write(f'    Enforce at limits {max_client:.2f} / {max_reference:.2f} would refuse {would_refuse} of {len(rows)} '
          f'({100.0 * would_refuse / len(rows):.1f}%); refused so far: {refused}')
