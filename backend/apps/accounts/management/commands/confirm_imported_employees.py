"""
One-off repair: confirm employees that a bulk import wrongly put on probation.

Before the 2026-12-17 fix the bulk import never set an employment status, so everyone it created got the model default (probation).
This command finds people who were created by a bulk import (they have an import invitation row) and are still on probation, and
confirms them, the same way the Confirmation action does (status confirmed, confirmation date, one audit log entry each).

It is a DRY RUN unless --apply is given: it only lists what it would change (employee IDs and counts, never names or emails).

    python manage.py confirm_imported_employees                                   # dry run, everyone from every bulk import
    python manage.py confirm_imported_employees --joined-before 01-10-2026        # leave recent joiners (still really on probation) alone
    python manage.py confirm_imported_employees --employee-ids 10000004 10000005  # only these people
    python manage.py confirm_imported_employees --batch <import-job-id> --apply   # one import only, for real
"""
from __future__ import annotations

import datetime
import logging

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog, User

logger = logging.getLogger(__name__)


def _date(raw: str) -> datetime.date:
    """Dates are written DD-MM-YYYY (the ISO YYYY-MM-DD form is also accepted)."""
    for pattern in ('%d-%m-%Y', '%Y-%m-%d'):
        try:
            return datetime.datetime.strptime(raw.strip(), pattern).date()
        except ValueError:
            continue
    raise CommandError(f'"{raw}" is not a date written as DD-MM-YYYY.')


def eligible_employees(*, employee_ids=None, batch=None, joined_before=None):
    """People created by a bulk import who are still on probation, oldest joiners first."""
    people = User.objects.filter(
        employment_status=User.EMPLOYMENT_STATUS_PROBATION, import_invites__isnull=False,
    ).distinct()
    if batch:
        people = people.filter(import_invites__batch_id=batch)
    if employee_ids:
        people = people.filter(employee_id__in=employee_ids)
    if joined_before:
        people = people.filter(date_of_joining__lt=joined_before)
    return people.order_by('date_of_joining', 'employee_id')


class Command(BaseCommand):
    help = 'Confirm employees that a bulk import wrongly left on probation (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Really change the people (without it nothing is written).')
        parser.add_argument('--employee-ids', nargs='+', help='Only these employee IDs.')
        parser.add_argument('--batch', help='Only people created by this one import (the import job id).')
        parser.add_argument('--joined-before', type=_date, help='Only people who joined before this date (DD-MM-YYYY).')
        parser.add_argument('--effective-date', type=_date, help='The confirmation date to record, DD-MM-YYYY (default: today).')

    def handle(self, *args, **options):
        people = list(eligible_employees(
            employee_ids=options['employee_ids'], batch=options['batch'], joined_before=options['joined_before'],
        ))
        effective = options['effective_date'] or timezone.localdate()
        self.stdout.write(f'{len(people)} employee(s) created by a bulk import are on probation and match the filters.')
        if people:
            self.stdout.write('Employee IDs: ' + ', '.join(person.employee_id for person in people))
        if not options['apply']:
            self.stdout.write(self.style.WARNING('Dry run: nothing was changed. Add --apply to confirm these people.'))
            return
        with transaction.atomic():
            for person in people:
                person.employment_status = User.EMPLOYMENT_STATUS_CONFIRMED
                person.confirmation_date = effective
                person.save(update_fields=['employment_status', 'confirmation_date', 'updated_at'])
                AuditLog.objects.create(
                    user=None, action='employee_confirmed', module='employees', object_id=str(person.id), branch=person.branch,
                    changes={'employee_id': person.employee_id, 'confirmation_date': effective.isoformat(),
                             'reason': 'Bulk import repair: imported employee wrongly left on probation', 'source': 'confirm_imported_employees'},
                )
        logger.info('confirm_imported_employees confirmed %s employee(s)', len(people))
        self.stdout.write(self.style.SUCCESS(f'Confirmed {len(people)} employee(s) with confirmation date {effective:%d-%m-%Y}.'))
