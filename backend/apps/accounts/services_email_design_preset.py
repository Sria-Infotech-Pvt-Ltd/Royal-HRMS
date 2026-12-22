"""Saved email designs: make one from an uploaded file, and make one the default (which puts it on the live mail design)."""
import re
import uuid

from django.core.files.base import ContentFile
from django.db import transaction

from apps.accounts.models import EmailDesign, EmailDesignPreset

HEX = re.compile(r'^#[0-9a-fA-F]{6}$')


class PresetError(ValueError):
    """A request the person can fix; the message is safe to show."""


def darker(colour: str, share: float = 0.55) -> str:
    """The colour mixed towards black: the dark start of the title band is made from the accent."""
    channels = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(c * (1 - share)):02x}' for c in channels)


def clean_name(raw, *, exclude_pk=None) -> str:
    name = ' '.join(str(raw or '').split())[:100]
    if not name:
        raise PresetError('Give the design a name.')
    if EmailDesignPreset.objects.exclude(pk=exclude_pk).filter(name__iexact=name).exists():
        raise PresetError('Another saved design already has this name.')
    return name


def clean_colour(raw, fallback: str) -> str:
    value = str(raw or '').strip() or fallback
    if not HEX.match(value):
        raise PresetError('Use a colour like #4f46e5.')
    return value.lower()


def create_preset(name: str, accent: str, hero: str, banner: bytes | None, footer: bytes | None, user) -> EmailDesignPreset:
    if not banner and not footer:
        raise PresetError('Choose at least the banner or the footer.')
    accent = clean_colour(accent, '#4f46e5')
    preset = EmailDesignPreset(name=clean_name(name), accent_color=accent, hero_color=clean_colour(hero, darker(accent)), created_by=user)
    for field, png in (('banner_image', banner), ('footer_image', footer)):
        if png:
            getattr(preset, field).save(f'{field[:6]}-{uuid.uuid4().hex[:10]}.png', ContentFile(png), save=False)
    preset.save()
    return preset


@transaction.atomic
def make_default(preset: EmailDesignPreset, user) -> EmailDesign:
    """The preset becomes the only default, and its colours and pictures go onto the live design that every mail uses."""
    EmailDesignPreset.objects.exclude(pk=preset.pk).update(is_default=False)
    EmailDesignPreset.objects.filter(pk=preset.pk).update(is_default=True)
    row = EmailDesign.objects.first() or EmailDesign()
    row.accent_color, row.hero_color = preset.accent_color, preset.hero_color
    # The same stored files are used, not copies; a file is only deleted when nothing uses it any more (see delete_preset).
    row.banner_image = preset.banner_image.name or None
    row.footer_image = preset.footer_image.name or None
    row.updated_by = user
    row.save()
    return row


def delete_preset(preset: EmailDesignPreset) -> None:
    live = EmailDesign.objects.first()
    in_use = {live.banner_image.name, live.footer_image.name} if live else set()
    for field in (preset.banner_image, preset.footer_image):
        if field and field.name not in in_use:
            field.delete(save=False)
    preset.delete()
