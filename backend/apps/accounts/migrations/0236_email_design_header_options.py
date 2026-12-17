"""Email Design: logo position and size, header style, company name beside the logo, and a divider line under the header."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0235_seed_internship_email_templates'),
    ]

    operations = [
        migrations.AddField(model_name='emaildesign', name='logo_position', field=models.CharField(default='left', max_length=10)),
        migrations.AddField(model_name='emaildesign', name='logo_size', field=models.CharField(default='medium', max_length=10)),
        migrations.AddField(model_name='emaildesign', name='header_style', field=models.CharField(default='white', max_length=10)),
        migrations.AddField(model_name='emaildesign', name='show_company_name', field=models.BooleanField(default=False)),
        migrations.AddField(model_name='emaildesign', name='show_header_divider', field=models.BooleanField(default=False)),
    ]
