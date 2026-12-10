"""
"Distance" lines for `face_clockin_report` (TEAM_CONTEXT plan Phase 1, Dec 2026): how many pixels punch faces had,
what the original share-of-frame rule and the pixel rule (frontend lib/faceApi/pixelGate.ts) each said about the same
frames, which camera resolutions were delivered, and the server's match distance per eye-distance bucket. This is the
evidence for setting NEXT_PUBLIC_FACE_PUNCH_MIN_IED / NEXT_PUBLIC_FACE_REGISTER_MIN_IED and for switching on
NEXT_PUBLIC_FACE_PIXEL_GATE. Read-only, numbers only (employees never named). Leading underscore: not a command.
"""
from __future__ import annotations

from collections import Counter
from statistics import median

# Eye-distance buckets (pixels the recognition network reads) for the server match-distance table.
IED_BUCKETS = ((0, 32), (32, 40), (40, 50), (50, 65), (65, 10_000))
_QUERY_CHUNK = 1000
_SUMMED_KEYS = ('n', 'ratio_ok', 'pixel_ok', 'rescued', 'newly_refused', 'preview_too_far', 'preview_rescued')


def _pct(part: int, whole: int) -> str:
    return f'{(100.0 * part / whole):.1f}%' if whole else 'n/a'


def _summaries(rows) -> list[dict]:
    return [
        r.details['distance'] for r in rows
        if isinstance(r.details, dict) and isinstance(r.details.get('distance'), dict)
    ]


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _bucket_label(low: int, high: int) -> str:
    return f'{low}+ px' if high >= 10_000 else f'{low}-{high} px'


def _bucket_of(ied: float) -> tuple[int, int] | None:
    for low, high in IED_BUCKETS:
        if low <= ied < high:
            return (low, high)
    return None


def _totals_lines(write, summaries: list[dict]) -> None:
    totals = Counter()
    medians, ratios = [], []
    for summary in summaries:
        for key in _SUMMED_KEYS:
            value = summary.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                totals[key] += value
        if (value := _number(summary.get('ied_p50'))) and value > 0:
            medians.append(value)
        if (value := _number(summary.get('ied_box_p50'))) and value > 0:
            ratios.append(value)
    write(f'    Distance ({len(summaries)} sessions, {totals["n"]} judged frames):')
    if medians:
        write(f'      Eye distance: median of session medians {median(medians):.1f} px; '
              f'eye distance / face box width {median(ratios):.2f}' if ratios else
              f'      Eye distance: median of session medians {median(medians):.1f} px')
    if totals['n']:
        write(f'      Frames accepted - share-of-frame rule: {_pct(totals["ratio_ok"], totals["n"])}, '
              f'pixel rule: {_pct(totals["pixel_ok"], totals["n"])}; called too far by the old rule but fine by '
              f'pixels: {totals["rescued"]}; accepted by the old rule but refused by pixels: {totals["newly_refused"]}')
    if totals['preview_too_far']:
        write(f'      Live preview "too far" frames: {totals["preview_too_far"]}, of which the pixel rule would accept '
              f'{_pct(totals["preview_rescued"], totals["preview_too_far"])}')


def _switch_and_camera_lines(write, rows) -> None:
    switches, sizes = Counter(), Counter()
    for r in rows:
        details = r.details if isinstance(r.details, dict) else {}
        flags = details.get('distance_switches')
        if isinstance(flags, dict):
            for key, value in flags.items():
                if value is True and isinstance(key, str):
                    switches[key[:32]] += 1
        size = details.get('video_size')
        if isinstance(size, str) and len(size) <= 16:
            sizes[size] += 1
    if sizes:
        write('      Camera resolution delivered: ' + ', '.join(f'{k}={v}' for k, v in sizes.most_common(6)))
    if switches:
        write('      Sessions with distance switches on: ' + ', '.join(f'{k}={v}' for k, v in sorted(switches.items())))


def _server_by_bucket_lines(write, rows, since) -> None:
    from apps.attendance.models import FaceVerificationAttempt

    bucket_by_session = {}
    for r in rows:
        details = r.details if isinstance(r.details, dict) else {}
        summary = details.get('distance')
        ied = _number(summary.get('ied_p50')) if isinstance(summary, dict) else None
        if r.capture_session_id and ied and ied > 0:
            bucket_by_session[r.capture_session_id] = _bucket_of(ied)
    if not bucket_by_session:
        return
    session_ids = list(bucket_by_session)
    attempts = []
    for start in range(0, len(session_ids), _QUERY_CHUNK):  # bounded IN lists on a long window
        attempts.extend(FaceVerificationAttempt.objects.filter(
            created_at__gte=since, capture_session_id__in=session_ids[start:start + _QUERY_CHUNK],
            distance__isnull=False,
        ).values_list('capture_session_id', 'distance', 'is_match'))
    per_bucket: dict[tuple[int, int], list[tuple[float, bool]]] = {}
    for session_id, distance, is_match in attempts:
        bucket = bucket_by_session.get(session_id)
        if bucket:
            per_bucket.setdefault(bucket, []).append((distance, is_match))
    if not per_bucket:
        return
    write('      Server match by eye distance (median distance, matched):')
    for bucket in IED_BUCKETS:
        values = per_bucket.get(bucket)
        if values:
            matched = sum(1 for _, ok in values if ok)
            write(f'        {_bucket_label(*bucket)}: {len(values)} attempts, median {median(d for d, _ in values):.3f}, '
                  f'matched {_pct(matched, len(values))}')


def distance_section(write, rows, since) -> None:
    """`rows` = this window's punch (purpose='verify') FaceCaptureTelemetry rows."""
    summaries = _summaries(rows)
    if not summaries:
        return
    _totals_lines(write, summaries)
    _switch_and_camera_lines(write, rows)
    _server_by_bucket_lines(write, rows, since)
