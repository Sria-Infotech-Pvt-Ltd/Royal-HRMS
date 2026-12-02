"""
Extra sections for `face_clockin_report` about the Dec 2026 Face ID upgrade (kept apart so the command stays under the
300-line rule). The leading underscore keeps Django from treating this module as a command. Numbers only.
"""
from __future__ import annotations

from statistics import median


def upgrade_section(write, since) -> None:
    from apps.attendance.models import FaceTemplate, FaceVerificationAttempt

    write('\n  [Face ID upgrade]')
    auto = FaceTemplate.objects.filter(source=FaceTemplate.SOURCE_AUTO_PUNCH)
    write(
        f'    Extra references: {auto.filter(is_active=True).count()} active for '
        f'{auto.filter(is_active=True).values("employee").distinct().count()} employee(s); '
        f'{auto.filter(created_at__gte=since).count()} learned and '
        f'{auto.filter(deactivated_at__gte=since).count()} switched off by HR in this window'
    )
    matched_extra = FaceVerificationAttempt.objects.filter(
        created_at__gte=since, is_match=True, matched_template__isnull=False,
    ).count()
    write(f'    Punches matched on an extra reference: {matched_extra}')

    scores = sorted(FaceVerificationAttempt.objects.filter(
        created_at__gte=since, passive_liveness_score__isnull=False,
    ).values_list('passive_liveness_score', flat=True))
    if scores:
        low = sum(1 for score in scores if score < 0.5)
        write(f'    Passive liveness: {len(scores)} scored captures, median {median(scores):.2f}, {low} below 0.50')

    shadow = FaceTemplate.objects.filter(source=FaceTemplate.SOURCE_SHADOW_ENROLMENT, is_active=True)
    logged = FaceVerificationAttempt.objects.filter(created_at__gte=since, shadow_distance__isnull=False).count()
    if shadow.exists() or logged:
        write(
            f'    New face model: {shadow.values("employee").distinct().count()} employee(s) enrolled; '
            f'{logged} punch(es) with a logged new-model distance (see face_shadow_calibration / face_shadow_status)'
        )
