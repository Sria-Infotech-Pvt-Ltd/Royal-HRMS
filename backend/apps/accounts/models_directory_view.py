import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class EmployeeDirectoryView(models.Model):
    """A person's own named setup of the Employee Directory: columns, filters and sort. Private to `user`: every lookup is by
    (id, user). `config` holds field keys and filter values only; it is checked against the owner's permissions both when it
    is saved and each time it is read, so a view never opens a field its owner may no longer see."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='directory_views')
    name = models.CharField(max_length=60)
    config = models.JSONField(default=dict)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'employee_directory_views'
        ordering = [Lower('name')]
        constraints = [
            models.UniqueConstraint('user', Lower('name'), name='uniq_directory_view_name_per_user'),
            models.UniqueConstraint(fields=['user'], condition=Q(is_default=True), name='uniq_default_directory_view_per_user'),
        ]

    def __str__(self):
        return f'{self.name} ({self.user_id})'
