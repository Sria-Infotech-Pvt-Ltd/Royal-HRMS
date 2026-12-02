"""
Read-only: how well the new recognition model separates people HERE, and which threshold to set (plan Phase 3).

  * genuine distances  - punches the old model accepted very confidently (<= 0.45) where the new model's distance to
                         that same employee's new-model reference was logged (FaceVerificationAttempt.shadow_distance);
  * impostor distances - every pair of DIFFERENT employees' new-model references (free: no extra data collected).

The suggested FACE_SHADOW_MATCH_MAX_DISTANCE is the impostor distance at the target false-match rate; the report also
shows what share of genuine punches would be refused at it. Prints numbers only - no names, no employee IDs.

    python manage.py face_shadow_calibration
    python manage.py face_shadow_calibration --target-fmr 0.0001 --model-version sface-2021dec-int8
"""
from __future__ import annotations

from itertools import combinations

from django.core.management.base import BaseCommand

from apps.attendance.services_face_shadow import SAMPLE_MAX_LEGACY_DISTANCE, configured_version
from apps.attendance.services_face_templates import euclidean_distance

MAX_REFERENCES = 600   # 600 references = ~180k impostor pairs; enough, and bounded


def quantile(sorted_values: list[float], fraction: float) -> float:
    index = min(len(sorted_values) - 1, max(0, int(fraction * len(sorted_values))))
    return sorted_values[index]


class Command(BaseCommand):
    help = 'Read-only: genuine vs impostor distances for the new face model, and a suggested threshold.'

    def add_arguments(self, parser):
        parser.add_argument('--model-version', default='', help='Model version (default: FACE_SHADOW_MODEL_VERSION).')
        parser.add_argument('--target-fmr', type=float, default=0.001,
                            help='Target false-match rate for the suggested threshold (default 0.001 = 0.1%%).')

    def handle(self, *args, **options):
        from apps.attendance.models import FaceTemplate, FaceVerificationAttempt

        version = options['model_version'] or configured_version()
        if not version:
            self.stdout.write('  No new model configured (FACE_SHADOW_MODEL_VERSION is empty) and no --model-version given.')
            return
        target = options['target_fmr']
        self.stdout.write(f'  New model: {version}   target false-match rate: {target:g}')

        genuine = sorted(FaceVerificationAttempt.objects.filter(
            shadow_model_version=version, shadow_distance__isnull=False, is_match=True,
            distance__lte=SAMPLE_MAX_LEGACY_DISTANCE,
        ).values_list('shadow_distance', flat=True))
        references = list(FaceTemplate.objects.filter(
            model_version=version, source=FaceTemplate.SOURCE_SHADOW_ENROLMENT, is_active=True,
        ).order_by('-created_at')[:MAX_REFERENCES])
        impostor = sorted(
            euclidean_distance(a.embedding, b.embedding)
            for a, b in combinations(references, 2)
            if a.employee_id != b.employee_id and len(a.embedding) == len(b.embedding)
        )
        self._describe('Genuine (same person)', genuine)
        self._describe('Impostor (different people)', impostor)
        self._suggest(genuine, impostor, target)

    def _describe(self, label: str, values: list[float]) -> None:
        if not values:
            self.stdout.write(f'    {label}: no data yet')
            return
        points = ', '.join(f'p{int(f * 100)}={quantile(values, f):.3f}' for f in (0.01, 0.05, 0.5, 0.95, 0.99))
        self.stdout.write(f'    {label}: n={len(values)}  {points}')

    def _suggest(self, genuine: list[float], impostor: list[float], target: float) -> None:
        if len(impostor) * target < 5 or len(genuine) < 30:
            self.stdout.write(
                f'  NOT ENOUGH DATA to suggest a threshold at {target:g}: need >= {int(5 / target)} impostor pairs and '
                f'>= 30 genuine punches (have {len(impostor)} and {len(genuine)}). Keep FACE_SHADOW_PRIMARY off.'
            )
            return
        threshold = quantile(impostor, target)
        refused = sum(1 for value in genuine if value > threshold) / len(genuine)
        self.stdout.write(
            f'  Suggested FACE_SHADOW_MATCH_MAX_DISTANCE={threshold:.3f}  '
            f'(about {target:.2%} of impostor pairs fall under it; {refused:.1%} of genuine punches would be refused).'
        )
        self.stdout.write('  Review with security before switching FACE_SHADOW_PRIMARY on.')
