"""
Management command: standardise_names

Brings the names already saved on user accounts into the one standard (Title Case, single spaces; see core/names.py).

Accounts on the reserved @example.com test domain are skipped (their names like "QA Lead" are deliberate).

Safe by default: without --apply it changes nothing and only reports how many names would change. Names are not printed
(they are personal data); use --show-masked to see them with the middle letters hidden. Each change is written to the audit
log as the old and new value.

Run:  python manage.py standardise_names            (report only)
      python manage.py standardise_names --apply    (make the changes)
"""
import logging

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import AuditLog, User
from core.names import clean_person_name

logger = logging.getLogger(__name__)


def _masked(name: str) -> str:
    return ' '.join(word[:1] + '*' * max(len(word) - 1, 0) for word in name.split())


class Command(BaseCommand):
    help = 'Put every saved user name into the standard format (Title Case, single spaces). Report only unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save the changes. Without it nothing is changed.')
        parser.add_argument('--show-masked', action='store_true', help='List the changes with the letters hidden (J*** S****).')

    def handle(self, *args, **options):
        changes = [(user, clean_person_name(user.full_name)) for user in User.objects.exclude(email__iendswith='@example.com').only('id', 'full_name').iterator()]
        changes = [(user, cleaned) for user, cleaned in changes if cleaned and cleaned != user.full_name]
        total = User.objects.count()
        self.stdout.write(f'{total} accounts checked, {len(changes)} names {"changed" if options["apply"] else "would change"}.')
        if options['show_masked']:
            for user, cleaned in changes:
                self.stdout.write(f'  {_masked(user.full_name)}  ->  {_masked(cleaned)}')
        if not options['apply']:
            self.stdout.write('Nothing was changed. Run again with --apply to save.')
            return
        with transaction.atomic():
            for user, cleaned in changes:
                old = user.full_name
                User.objects.filter(pk=user.pk).update(full_name=cleaned)
                AuditLog.objects.create(action='name_standardised', module='accounts', object_id=str(user.pk),
                                        changes={'full_name': {'from': old, 'to': cleaned}})
        logger.info('standardise_names: %s names updated', len(changes))
