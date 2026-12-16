"""Copy each employee's existing previous-experience fields
(EmployeeProfile.previous_employer / previous_designation / leaving_reason)
into one EmployeeExperience record. Additive: the profile fields are kept
(they now mirror the first record), nothing is deleted or changed. Safe to
re-run: profiles that already have a record are skipped."""
from django.db import migrations


def backfill(apps, schema_editor):
    EmployeeProfile = apps.get_model('accounts', 'EmployeeProfile')
    EmployeeExperience = apps.get_model('accounts', 'EmployeeExperience')
    have = set(EmployeeExperience.objects.values_list('user_id', flat=True))
    batch = []
    profiles = (EmployeeProfile.objects
                .values('user_id', 'previous_employer', 'previous_designation', 'leaving_reason')
                .iterator(chunk_size=500))
    for p in profiles:
        employer    = (p['previous_employer'] or '').strip()
        designation = (p['previous_designation'] or '').strip()
        reason      = (p['leaving_reason'] or '').strip()
        if not (employer or designation or reason) or p['user_id'] in have:
            continue
        batch.append(EmployeeExperience(user_id=p['user_id'], order=0, employer=employer,
                                        designation=designation, leaving_reason=reason))
        if len(batch) >= 500:
            EmployeeExperience.objects.bulk_create(batch)
            batch = []
    if batch:
        EmployeeExperience.objects.bulk_create(batch)


def unbackfill(apps, schema_editor):
    # The profile fields were never changed, so removing the records is a
    # full reverse.
    apps.get_model('accounts', 'EmployeeExperience').objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0106_employeeexperience'),
    ]

    operations = [
        migrations.RunPython(backfill, unbackfill),
    ]
