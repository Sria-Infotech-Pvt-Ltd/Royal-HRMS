from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: one column, False for every existing course (nothing starts blocking)."""

    dependencies = [
        ("training", "0004_trainingmaterial_video_object_key"),
    ]

    operations = [
        migrations.AddField(
            model_name="trainingcourse",
            name="block_clock_in",
            field=models.BooleanField(default=False),
        ),
    ]
