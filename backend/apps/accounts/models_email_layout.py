import uuid

from django.conf import settings
from django.db import models


class EmailLayout(models.Model):
    """A template's own email design, built from blocks in the email builder (heading, text, image, button...). `data` holds
    {"settings": {...}, "blocks": [...]}; apps.accounts.email_blocks draws it. A template with no active layout keeps using the
    company-wide Email Design (EmailDesign) around its plain body, exactly as before."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template   = models.OneToOneField('accounts.EmailTemplate', on_delete=models.CASCADE, related_name='layout')
    data       = models.JSONField(default=dict)
    is_active  = models.BooleanField(default=False, help_text='When off, the template uses the company-wide Email Design instead.')
    version    = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        db_table = 'hrms_email_layouts'

    def __str__(self) -> str:
        return f'Layout of {self.template_id} (v{self.version})'


class EmailLayoutVersion(models.Model):
    """One saved state of a layout, kept so an earlier design can be compared and restored."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    layout     = models.ForeignKey(EmailLayout, on_delete=models.CASCADE, related_name='versions')
    number     = models.PositiveIntegerField()
    data       = models.JSONField(default=dict)
    note       = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        db_table = 'hrms_email_layout_versions'
        ordering = ['-number']
        constraints = [models.UniqueConstraint(fields=['layout', 'number'], name='uniq_email_layout_version_number')]

    def __str__(self) -> str:
        return f'{self.layout_id} v{self.number}'
