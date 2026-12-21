"""
Formats the people's names already saved, the same way new ones are now saved ("RAVI KUMAR" -> "Ravi Kumar").

    python manage.py format_person_names           # dry run: counts what would change, writes nothing
    python manage.py format_person_names --apply   # writes the changes, one audit entry per record

Covers every field in core.person_names.PERSON_NAME_FIELDS. Names that must match a document (Aadhaar, bank account,
ID document) are not in that list and are never touched. The output shows counts only, never the names themselves.
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog
from core.person_names import PERSON_NAME_FIELDS, format_person_name

AUDIT_ACTION = 'person_name_formatted'
# Audit "module" per model, matching the values the rest of the app already writes; anything else is "employees".
_AUDIT_MODULE = {
    'accounts.Company':                  'company',
    'accounts.CompanyDirector':          'company_director',
    'platform_core.AuthorisedSignatory': 'company',
    'recruitment.Candidate':             'recruitment',
    'recruitment.CandidateProfile':      'recruitment',
}


class Command(BaseCommand):
    help = "Format saved people's names as 'Ravi Kumar' (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Write the changes (default is a dry run).')

    def handle(self, *args, **options):
        should_apply = options['apply']
        total = 0
        with transaction.atomic():  # all or nothing
            for label, fields in PERSON_NAME_FIELDS.items():
                changed = self._format_model(apps.get_model(label), fields, should_apply)
                total += changed
                self.stdout.write(f'{label}: {changed} record(s)')
        verb = 'Updated' if should_apply else 'Would update (dry run)'
        self.stdout.write(f'{verb}: {total} record(s).')

    def _format_model(self, model, fields, should_apply) -> int:
        label = model._meta.label
        has_updated_at = any(field.name == 'updated_at' for field in model._meta.concrete_fields)
        changed = 0
        # _base_manager: every row, whatever filtering a model's default manager adds.
        for row in model._base_manager.values('pk', *fields).iterator(chunk_size=500):
            before = {field: row[field] for field in fields if format_person_name(row[field]) != row[field]}
            if not before:
                continue
            changed += 1
            if not should_apply:
                continue
            after = {field: format_person_name(value) for field, value in before.items()}
            stamp = {'updated_at': timezone.now()} if has_updated_at else {}
            model._base_manager.filter(pk=row['pk']).update(**after, **stamp)
            AuditLog.objects.create(
                user=None, action=AUDIT_ACTION, module=_AUDIT_MODULE.get(label, 'employees'),
                object_id=str(row['pk']), changes={'model': label, 'before': before, 'after': after},
            )
        return changed
