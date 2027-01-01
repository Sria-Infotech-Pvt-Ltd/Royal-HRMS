"""
Read-only: employees whose recent punches need a look (services_face_anomalies), for the whole organisation.
Lists employee IDs only (no names) so the output can be pasted into tickets.

    python manage.py face_anomaly_report
    python manage.py face_anomaly_report --days 14
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.attendance.services_face_anomalies import face_anomalies


class Command(BaseCommand):
    help = 'Read-only: employees with repeated refusals, lockouts, borderline face results, new devices or location jumps.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=7)

    def handle(self, *args, **options):
        # Scoped as an active superuser (full access) - the report is organisation-wide by design.
        superuser = get_user_model().objects.filter(is_superuser=True, is_active=True, login_disabled=False).first()
        if superuser is None:
            self.stdout.write('  No active superuser to scope the report with - nothing to report.')
            return
        rows = face_anomalies(superuser, options['days'])
        ids = dict(get_user_model().objects.filter(pk__in=[r['employee'] for r in rows]).values_list('pk', 'employee_id'))
        self.stdout.write(f'  Last {options["days"]} day(s): {len(rows)} employee(s) to look at')
        for row in rows:
            flags = ', '.join(f'{name}={count}' for name, count in sorted(row['flags'].items()))
            self.stdout.write(f'    - {ids.get(row["employee"]) or "no employee ID"}: {flags}')
