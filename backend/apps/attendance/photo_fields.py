"""Adds `profile_photo_url` to attendance rows that name a person only by employee code (two queries in total, however many rows)."""
from django.contrib.auth import get_user_model

from core.person_photos import photo_urls_for


def add_photo_urls(rows, request, code_key: str = 'employee_id'):
    """Set row['profile_photo_url'] (link or None) on every dict in `rows`; returns `rows`."""
    rows = list(rows)
    codes = {row.get(code_key) for row in rows if row.get(code_key)}
    pk_by_code = dict(get_user_model().objects.filter(employee_id__in=codes).values_list('employee_id', 'pk')) if codes else {}
    links = photo_urls_for(pk_by_code.values(), request)
    for row in rows:
        row['profile_photo_url'] = links.get(pk_by_code.get(row.get(code_key)))
    return rows
