from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive only: where a material's optimized MP4 copy is published. Every existing material
    gets {} (none) — nothing is converted, deleted or changed by this migration."""

    dependencies = [
        ("training", "0006_trainingmaterial_hls"),
    ]

    operations = [
        migrations.AddField(
            model_name="trainingmaterial", name="optimized_mp4",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
