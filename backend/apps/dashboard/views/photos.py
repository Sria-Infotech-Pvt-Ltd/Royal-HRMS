"""Adds each person's profile photo link to dashboard rows that identify people by employee code.

The dashboard builders cache their rows (without links, so a new photo shows at once and the link matches the host the viewer used);
the link is added here, on the way out, with two queries however many rows there are.
"""
from django.contrib.auth import get_user_model

from core.person_photos import photo_urls_for


def attach_photos(rows, request, code_key='employee_id'):
    """Copies of `rows` with `profile_photo_url` (a link, or None for no photo) beside each person's employee code."""
    codes = {row.get(code_key) for row in rows if row.get(code_key)}
    ids_by_code = {}
    if codes:
        ids_by_code = dict(get_user_model().objects.filter(employee_id__in=codes).values_list('employee_id', 'pk'))
    links = photo_urls_for(ids_by_code.values(), request)
    return [{**row, 'profile_photo_url': links.get(ids_by_code.get(row.get(code_key)))} for row in rows]
