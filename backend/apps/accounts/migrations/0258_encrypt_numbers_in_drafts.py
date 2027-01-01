"""Encrypts the PAN, Aadhaar, passport, UAN and bank account numbers inside unfinished hires and saved edit drafts. New drafts are
written this way already (services_draft_secrets), and both forms can be read, so this may run at any time and more than once."""
from django.db import migrations

SECRET_FIELDS = ('pan_number', 'aadhaar_number', 'passport_number', 'uan_number', 'account_number')
PREFIX = 'enc:'
BATCH = 200


def _is_open(value) -> bool:
    return isinstance(value, (str, int)) and value not in ('', 0) and not str(value).startswith(PREFIX)


def _sealed(values: dict) -> dict | None:
    """The values with every number encrypted; None when there is nothing to do."""
    from core.encrypted_fields import seal_text

    found = {field: f'{PREFIX}{seal_text(str(values[field]))}' for field in SECRET_FIELDS if _is_open(values.get(field))}
    return {**values, **found} if found else None


def encrypt_numbers(apps, schema_editor):
    HireAction = apps.get_model('accounts', 'HireAction')
    for action in HireAction.objects.only('pk', 'draft_data').iterator(chunk_size=BATCH):
        sealed = _sealed(action.draft_data) if isinstance(action.draft_data, dict) else None
        if sealed is not None:
            HireAction.objects.filter(pk=action.pk).update(draft_data=sealed)
    EditDraft = apps.get_model('accounts', 'EmployeeEditDraft')
    for draft in EditDraft.objects.only('pk', 'data').iterator(chunk_size=BATCH):
        statutory = draft.data.get('statutory') if isinstance(draft.data, dict) else None
        sealed = _sealed(statutory) if isinstance(statutory, dict) else None
        if sealed is not None:
            EditDraft.objects.filter(pk=draft.pk).update(data={**draft.data, 'statutory': sealed})


class Migration(migrations.Migration):
    dependencies = [('accounts', '0257_dotted_line_then_next_manager')]
    # Not undone on the way back: the numbers would be readable again, and the code reads both forms.
    operations = [migrations.RunPython(encrypt_numbers, migrations.RunPython.noop)]
