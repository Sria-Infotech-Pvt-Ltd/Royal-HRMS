"""
Read-only: pairs of active employees whose registered Face IDs look like the same person (employee IDs only).

Usually one person with two accounts (a test account, a rehire), or a registration made with the wrong person's face. Up
to services_face_colleagues.SAME_PERSON_DISTANCE both can still punch; further apart but still close, each may be refused
as "fits someone else" - deactivate the unused account or register the right face again.

    python manage.py face_duplicate_registrations
    python manage.py face_duplicate_registrations --max-distance 0.55
"""
from __future__ import annotations

import math
from itertools import combinations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.attendance.services_face_colleagues import active_references


class Command(BaseCommand):
    help = 'Read-only: pairs of active employees whose registered Face IDs look like the same person.'

    def add_arguments(self, parser):
        parser.add_argument('--max-distance', type=float, default=0.5, help='Report pairs this close or closer (default 0.5).')

    def handle(self, *args, **options):
        references = [ref for ref in active_references() if ref.is_registration]
        pairs = sorted(
            (math.dist(a.embedding, b.embedding), a.employee_id, b.employee_id)
            for a, b in combinations(references, 2)
            if len(a.embedding) == len(b.embedding) and a.model_version == b.model_version
            and math.dist(a.embedding, b.embedding) <= options['max_distance']
        )
        codes = dict(get_user_model().objects.filter(
            pk__in={pk for _, first, second in pairs for pk in (first, second)},
        ).values_list('pk', 'employee_id'))
        self.stdout.write(f'  Active Face IDs: {len(references)}; pairs within {options["max_distance"]}: {len(pairs)}')
        for distance, first, second in pairs:
            self.stdout.write(f'    - {codes.get(first) or "no employee ID"} / {codes.get(second) or "no employee ID"}: {distance:.3f}')
