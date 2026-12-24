"""One place that turns a person's stored profile photo into the link a screen can show.

Every list that draws a round picture of a person (approvals, leave calendar, face-ID, separation, ...) should send
`profile_photo_url` built here, so the screens agree and never run one photo query per row.

    photo_urls_for([employee_id, ...], request)  -> {employee_id: url}   (only people who HAVE a photo are in the dict)
    photo_url_of(user, request)                  -> url | None           (a User object already in memory)

A person with no photo is simply absent: the screen then shows their initials.
"""
import logging

from django.contrib.auth import get_user_model

logger = logging.getLogger(__name__)


def _absolute(url: str, request) -> str:
    return request.build_absolute_uri(url) if request is not None else url


def photo_url_of(user, request=None) -> str | None:
    """The photo link of a User instance, or None when the person has no photo."""
    if user is None or not getattr(user, 'profile_photo', None):
        return None
    try:
        return _absolute(user.profile_photo.url, request)
    except (ValueError, OSError):  # file storage could not build a link: show initials instead of failing the whole list
        logger.warning('A profile photo link could not be built.')
        return None


def photo_urls_for(user_ids, request=None) -> dict:
    """{user id: photo link} for every id in `user_ids` that has a photo, in ONE query."""
    ids = {user_id for user_id in user_ids if user_id}
    if not ids:
        return {}
    model = get_user_model()
    storage = model._meta.get_field('profile_photo').storage
    links = {}
    for user_id, name in model.objects.filter(pk__in=ids).exclude(profile_photo='').exclude(profile_photo__isnull=True).values_list('pk', 'profile_photo'):
        try:
            links[user_id] = _absolute(storage.url(name), request)
        except (ValueError, OSError):
            logger.warning('A profile photo link could not be built.')
    return links
