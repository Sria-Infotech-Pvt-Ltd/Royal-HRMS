import uuid

from django.conf import settings
from django.db import models

from core.storage import email_design_image_upload_path


class EmailDesignPreset(models.Model):
    """A saved email design made from an uploaded image, PDF or Word file: its brand colours and a banner and footer picture cut out of it.
    Making one the default copies it onto the live design (EmailDesign), which is what every outgoing mail uses; the preset itself stays,
    so another one can be chosen later. At most one preset is the default."""
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name         = models.CharField(max_length=100, unique=True)
    accent_color = models.CharField(max_length=7, default='#4f46e5')
    hero_color   = models.CharField(max_length=7, default='#1e1b4b')
    banner_image = models.ImageField(upload_to=email_design_image_upload_path, null=True, blank=True)
    footer_image = models.ImageField(upload_to=email_design_image_upload_path, null=True, blank=True)
    is_default   = models.BooleanField(default=False)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)
    created_by   = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        db_table = 'hrms_email_design_presets'
        ordering = ['name']

    def __str__(self) -> str:
        return self.name
