from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive only: HLS streaming state + the length detected from the file. Every existing material
    gets hls_status='' and detected_duration_seconds=NULL — nothing is converted or changed by this."""

    dependencies = [
        ("training", "0005_trainingcourse_block_clock_in"),
    ]

    operations = [
        migrations.AddField(
            model_name="trainingmaterial", name="detected_duration_seconds",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="trainingmaterial", name="hls_status",
            field=models.CharField(blank=True, default="", max_length=12, choices=[
                ("pending", "Pending"), ("processing", "Processing"), ("ready", "Ready"), ("failed", "Failed")]),
        ),
        migrations.AddField(
            model_name="trainingmaterial", name="hls_prefix",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="trainingmaterial", name="hls_variants",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="trainingmaterial", name="hls_error",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="trainingmaterial", name="hls_attempts",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="trainingmaterial", name="hls_updated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
