"""Give every HR seat and team-manager seat that has no permissions yet its starter set (see services_default_seat_permissions).

Report only unless --apply. Never changes a seat that already has any permission, and never removes anything. Prints counts
and seat titles only (no personal data).
"""
from django.core.management.base import BaseCommand

from apps.accounts.models import Position
from apps.accounts.services_default_seat_permissions import apply_default_permissions, default_set_for


class Command(BaseCommand):
    help = 'Report (or with --apply, give) starter permissions to HR and team-manager seats that have none.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Make the change; without it nothing is written.')

    def handle(self, *args, **options):
        seats = Position.objects.filter(is_active=True, position_permissions__isnull=True).select_related('org_unit').distinct()
        due = [(seat, default_set_for(seat)) for seat in seats]
        due = [(seat, chosen[0]) for seat, chosen in due if chosen]
        for seat, name in due:
            self.stdout.write(f'  {seat.title} ({seat.org_unit.name}) -> {name}')
        changed = sum(apply_default_permissions(seat) for seat, _ in due) if options['apply'] else 0
        verb = f'{changed} seat(s) updated' if options['apply'] else f'{len(due)} seat(s) would be updated; run again with --apply'
        self.stdout.write(self.style.SUCCESS(verb))
