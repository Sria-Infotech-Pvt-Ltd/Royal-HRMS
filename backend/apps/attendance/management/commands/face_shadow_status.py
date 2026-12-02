"""
Read-only: how far the silent move to the new recognition model has got (plan Phase 3), and who is left over.

  * employees with an approved Face ID, how many already have a new-model reference, how many are collecting samples;
  * --stragglers: employee IDs (never names) with an approved Face ID and still no new-model reference after
    --days of the new model running. They are the ONLY people who should be asked to re-register (plan item 3.7).

    python manage.py face_shadow_status
    python manage.py face_shadow_status --stragglers --days 42
"""
from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.attendance.services_face_shadow import configured_version


class Command(BaseCommand):
    help = 'Read-only: progress of the silent new-model enrolment, and the employees still without a new reference.'

    def add_arguments(self, parser):
        parser.add_argument('--model-version', default='', help='Model version (default: FACE_SHADOW_MODEL_VERSION).')
        parser.add_argument('--stragglers', action='store_true', help='List employee IDs still without a reference.')
        parser.add_argument('--days', type=int, default=42,
                            help='Only call someone a straggler once their registration is at least this old (default 42).')

    def handle(self, *args, **options):
        from apps.attendance.models import FaceRegistrationRequest, FaceShadowSample, FaceTemplate

        version = options['model_version'] or configured_version()
        if not version:
            self.stdout.write('  No new model configured (FACE_SHADOW_MODEL_VERSION is empty) and no --model-version given.')
            return
        active = FaceRegistrationRequest.objects.filter(is_active=True, status=FaceRegistrationRequest.STATUS_APPROVED)
        enrolled_ids = set(FaceTemplate.objects.filter(
            model_version=version, source=FaceTemplate.SOURCE_SHADOW_ENROLMENT, is_active=True,
            registration__in=active,
        ).values_list('registration_id', flat=True))
        collecting_ids = set(FaceShadowSample.objects.filter(
            model_version=version, registration__in=active,
        ).values_list('registration_id', flat=True)) - enrolled_ids
        total = active.count()
        self.stdout.write(f'  New model: {version}')
        self.stdout.write(f'    Employees with an approved Face ID: {total}')
        self.stdout.write(f'    With a new-model reference:         {len(enrolled_ids)} ({_pct(len(enrolled_ids), total)})')
        self.stdout.write(f'    Collecting samples:                 {len(collecting_ids)}')
        self.stdout.write(f'    Not started:                        {total - len(enrolled_ids) - len(collecting_ids)}')

        if options['stragglers']:
            cutoff = timezone.now() - timedelta(days=options['days'])
            stragglers = (
                active.exclude(pk__in=enrolled_ids).filter(created_at__lte=cutoff)
                .values_list('employee__employee_id', flat=True).order_by('employee__employee_id')
            )
            self.stdout.write(f'\n  Still without a new-model reference after {options["days"]} days: {stragglers.count()}')
            for employee_id in stragglers[:500]:
                self.stdout.write(f'    - {employee_id or "no employee ID"}')


def _pct(part: int, whole: int) -> str:
    return f'{100.0 * part / whole:.1f}%' if whole else 'n/a'
