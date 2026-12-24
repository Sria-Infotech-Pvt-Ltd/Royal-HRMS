"""Mark onboarding documents Verified for employees whose onboarding HR already approved.

Before approval needed every upload reviewed, HR could approve once the REQUIRED documents were verified, and optional uploads stayed
Pending, so they still show Pending in the employee's own Documents module. Approval is HR's decision on the whole submission, so for
people already approved this records those leftovers as verified with a note saying so.

Report only unless --apply. Only touches documents still Pending of employees whose onboarding is complete; never a document flagged
Needs correction. Prints counts only (no names). Every employee changed gets an audit-log entry.
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog, EmployeeDocument, User

NOTE = 'Verified automatically: onboarding was approved before every upload had to be reviewed.'


class Command(BaseCommand):
    help = 'Report (or with --apply, verify) Pending onboarding documents of already-approved employees.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Make the change; without it nothing is written.')

    def handle(self, *args, **options):
        pending = EmployeeDocument.objects.filter(
            verification_status=EmployeeDocument.VERIFICATION_PENDING, user__onboarding_status=User.ONBOARDING_COMPLETE)
        people = list(pending.values_list('user_id', flat=True).distinct())
        self.stdout.write(f'{pending.count()} pending document(s) of {len(people)} approved employee(s).')
        if not options['apply']:
            self.stdout.write(self.style.WARNING('Nothing written. Run again with --apply.'))
            return
        with transaction.atomic():
            for user_id in people:
                mine = pending.filter(user_id=user_id)
                count = mine.update(verification_status=EmployeeDocument.VERIFICATION_VERIFIED, verification_note=NOTE,
                                    verified_at=timezone.now())
                AuditLog.objects.create(user=None, action='onboarding_documents_verified_backfill', module='accounts',
                                        object_id=str(user_id), changes={'documents': count})
        self.stdout.write(self.style.SUCCESS(f'{pending.count()} left pending; {len(people)} employee(s) updated.'))
