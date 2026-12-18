"""
Public application forms and links.

Schema: Candidate.source, plus ApplicationForm / ApplicationFormVersion /
ApplicationLink / CandidateApplication (new tables only; nothing existing is
altered apart from the added column).

Data:
  * Candidate.source backfill — only where the origin can be identified:
      referral     referral_by is set;
      manual       the "Added to interview list" log the HR Add Candidate
                   screen has always written;
      bulk_import  created by the user of a bulk-import audit entry, in the
                   minutes before it, and exactly as many as it recorded.
    Everything else stays '' ("Not recorded") rather than being guessed.
  * Two email templates (get_or_create: an edited template is never replaced).
"""
from datetime import timedelta

import core.storage
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


_BULK_WINDOW = timedelta(minutes=10)


def backfill_source(apps, schema_editor):
    Candidate = apps.get_model('recruitment', 'Candidate')
    CandidateLog = apps.get_model('recruitment', 'CandidateLog')
    AuditLog = apps.get_model('accounts', 'AuditLog')

    unset = Candidate.objects.filter(source='')
    unset.filter(referral_by__isnull=False).update(source='referral')

    manual_ids = (CandidateLog.objects.filter(title='Added to interview list')
                  .values_list('candidate_id', flat=True))
    unset.filter(referral_by__isnull=True, pk__in=manual_ids).update(source='manual')

    for entry in AuditLog.objects.filter(action='bulk_candidate_import').order_by('created_at'):
        created = (entry.changes or {}).get('created') or 0
        if not created or entry.user_id is None:
            continue
        ids = list(Candidate.objects.filter(
            source='', referral_by__isnull=True, added_by_id=entry.user_id,
            created_at__gte=entry.created_at - _BULK_WINDOW, created_at__lte=entry.created_at,
        ).values_list('pk', flat=True))
        if ids and len(ids) == created:
            Candidate.objects.filter(pk__in=ids).update(source='bulk_import')


_TEMPLATES = [
    {
        'name':          'candidate_application_received',
        'display_name':  'Application Received — Candidate',
        'description':   'Sent to a candidate who applies through an application link.',
        'template_type': 'recruitment',
        'subject':       'We have received your application — {company_name}',
        'body': (
            '<p>Dear {candidate_name},</p>'
            '<p>Thank you for applying for the <strong>{position_applied}</strong> role at '
            '<strong>{company_name}</strong>. We have received your application.</p>'
            '<p>Our recruitment team will review it, and if your profile matches our requirements '
            'we will contact you about the next steps.</p>'
            '<p>Warm regards,<br/><strong>HR Team — {company_name}</strong></p>'
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': ['candidate_name', 'position_applied', 'branch_name', 'company_name'],
    },
    {
        'name':          'candidate_application_hr',
        'display_name':  'New Application — Recruitment Team',
        'description':   'Sent to recruitment users when a candidate applies through an application link.',
        'template_type': 'recruitment',
        'subject':       'New job application — {position}',
        'body': (
            '<p>Dear {recipient_name},</p>'
            '<p><strong>{candidate_name}</strong> has applied for the <strong>{position}</strong> role '
            'through an application link.</p>'
            '<p style="color:#888;font-size:13px;">Branch: {branch_name}</p>'
            '<p>The candidate is on the Interview List with the status Pending. Open the Interview List '
            'to review the application and resume.</p>'
            '<p>Regards,<br/><strong>{company_name}</strong></p>'
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': ['recipient_name', 'candidate_name', 'position', 'branch_name', 'company_name'],
    },
]


def seed_templates(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    for tpl in _TEMPLATES:
        EmailTemplate.objects.get_or_create(
            name=tpl['name'], defaults={k: v for k, v in tpl.items() if k != 'name'})


def remove_templates(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    EmailTemplate.objects.filter(name__in=[t['name'] for t in _TEMPLATES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("branch", "0008_merge_0007"),
        ("recruitment", "0015_candidate_interview_rounds"),
        ("accounts", "0042_clean_employee_role_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="candidate",
            name="source",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "Not recorded"),
                    ("manual", "Added by HR"),
                    ("bulk_import", "Bulk import"),
                    ("referral", "Employee referral"),
                    ("public_link", "Application link"),
                ],
                db_index=True,
                default="",
                max_length=20,
            ),
        ),
        migrations.CreateModel(
            name="ApplicationForm",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=150)),
                ("description", models.TextField(blank=True)),
                ("fields", models.JSONField(default=list)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="application_forms_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "hrms_application_forms",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="ApplicationFormVersion",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("version", models.PositiveIntegerField()),
                ("fields", models.JSONField(default=list)),
                ("published_at", models.DateTimeField(auto_now_add=True)),
                (
                    "form",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="versions",
                        to="recruitment.applicationform",
                    ),
                ),
                (
                    "published_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "hrms_application_form_versions",
                "ordering": ["form", "-version"],
            },
        ),
        migrations.AddField(
            model_name="applicationform",
            name="current_version",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="recruitment.applicationformversion",
            ),
        ),
        migrations.CreateModel(
            name="ApplicationLink",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("position", models.CharField(max_length=200)),
                ("token", models.CharField(max_length=64, unique=True)),
                ("is_active", models.BooleanField(default=True)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("max_submissions", models.PositiveIntegerField(blank=True, null=True)),
                ("submission_count", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "branch",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="application_links",
                        to="branch.branch",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="application_links_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "form",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="links",
                        to="recruitment.applicationform",
                    ),
                ),
            ],
            options={
                "db_table": "hrms_application_links",
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="CandidateApplication",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("answers", models.JSONField(default=dict)),
                (
                    "resume",
                    models.FileField(
                        blank=True,
                        max_length=255,
                        storage=core.storage.AuthenticatedRawMediaCloudinaryStorage(),
                        upload_to=core.storage.candidate_resume_upload_path,
                    ),
                ),
                ("resume_name", models.CharField(blank=True, max_length=150)),
                ("resume_type", models.CharField(blank=True, max_length=10)),
                ("submitted_at", models.DateTimeField(auto_now_add=True)),
                (
                    "candidate",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="application",
                        to="recruitment.candidate",
                    ),
                ),
                (
                    "form_version",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="applications",
                        to="recruitment.applicationformversion",
                    ),
                ),
                (
                    "link",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="applications",
                        to="recruitment.applicationlink",
                    ),
                ),
            ],
            options={
                "db_table": "hrms_candidate_applications",
            },
        ),
        migrations.AddConstraint(
            model_name="applicationformversion",
            constraint=models.UniqueConstraint(
                fields=("form", "version"), name="uniq_application_form_version"
            ),
        ),
        migrations.RunPython(backfill_source, migrations.RunPython.noop),
        migrations.RunPython(seed_templates, remove_templates),
    ]
