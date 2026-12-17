"""Saving, versioning and drawing a template's block-built email design (the models are in models_email_layout)."""
import logging

from django.db import transaction

from apps.accounts.email_blocks import BLOCK_TYPES, MAX_BLOCKS, normalise_settings, render_layout
from apps.accounts.email_blocks_safe import clean_rich_text, is_allowed_link
from apps.accounts.models import EmailLayout, EmailLayoutVersion

logger = logging.getLogger(__name__)

MAX_VERSIONS = 50
MAX_DATA_BYTES = 200_000
RICH_PROPS = ('html', 'left', 'right')
LINK_PROPS = ('url', 'link')


class LayoutError(ValueError):
    """The design is not acceptable; the message says which block and why, and is safe to show to HR."""


def company_context() -> dict:
    """The company values every design can use: {company_name}, {company_logo}, {company_address}, {company_website}."""
    from apps.accounts.utils import _get_company_branding

    name, logo, website, address = _get_company_branding()
    return {'company_name': name or 'Aira HRMS', 'company_logo': logo, 'company_address': address, 'company_website': website}


def starter_layout(template) -> dict:
    """A first design for a template: header, the template's own text, footer. Editing it never touches the template's text."""
    return {
        'settings': normalise_settings({}),
        'blocks': [
            {'id': 'b1', 'type': 'header', 'props': {'logo_position': 'left', 'logo_size': 'medium', 'show_name': False}},
            {'id': 'b2', 'type': 'heading', 'props': {'text': template.subject, 'size': 'lg', 'align': 'left'}},
            {'id': 'b3', 'type': 'text', 'props': {'html': clean_rich_text(template.body), 'size': 15, 'align': 'left'}},
            {'id': 'b4', 'type': 'footer', 'props': {'show_address': True, 'show_website': True, 'note': '', 'align': 'left'}},
        ],
    }


def validate_design(data) -> dict:
    """The design with its settings normalised and rich text cleaned; raises LayoutError naming the first problem."""
    if not isinstance(data, dict):
        raise LayoutError('The design must be an object with settings and blocks.')
    blocks = data.get('blocks')
    if not isinstance(blocks, list):
        raise LayoutError('The design must have a list of blocks.')
    if len(blocks) > MAX_BLOCKS:
        raise LayoutError(f'A design can have at most {MAX_BLOCKS} blocks.')
    clean_blocks = []
    for index, block in enumerate(blocks, start=1):
        if not isinstance(block, dict) or block.get('type') not in BLOCK_TYPES:
            raise LayoutError(f'Block {index} has an unknown type.')
        props = block.get('props') if isinstance(block.get('props'), dict) else {}
        props = dict(props)
        for name in RICH_PROPS:
            if name in props:
                props[name] = clean_rich_text(str(props[name]))
        for name in LINK_PROPS:
            if props.get(name) and not is_allowed_link(str(props[name])):
                raise LayoutError(f'Block {index} ({block["type"]}): links must start with https://, http://, mailto: or tel: (or be a {{variable}}).')
        clean_blocks.append({'id': str(block.get('id') or f'b{index}')[:40], 'type': block['type'], 'props': props})
    return {'settings': normalise_settings(data.get('settings')), 'blocks': clean_blocks}


def _snapshot(layout: EmailLayout, user, note: str) -> None:
    EmailLayoutVersion.objects.create(layout=layout, number=layout.version, data=layout.data, note=note[:200], created_by=user)
    stale = list(layout.versions.order_by('-number').values_list('pk', flat=True)[MAX_VERSIONS:])
    if stale:
        EmailLayoutVersion.objects.filter(pk__in=stale).delete()


@transaction.atomic
def save_layout(template, data, is_active: bool, user, note: str = '') -> EmailLayout:
    design = validate_design(data)
    if len(str(design)) > MAX_DATA_BYTES:
        raise LayoutError('The design is too large.')
    layout = EmailLayout.objects.select_for_update().filter(template=template).first()
    if layout is None:
        layout = EmailLayout(template=template, version=0)
    layout.data = design
    layout.is_active = bool(is_active)
    layout.version += 1
    layout.updated_by = user
    layout.save()
    _snapshot(layout, user, note)
    return layout


@transaction.atomic
def restore_version(layout: EmailLayout, number: int, user) -> EmailLayout:
    old = layout.versions.filter(number=number).first()
    if old is None:
        raise LayoutError('That version does not exist.')
    layout.data = old.data
    layout.version += 1
    layout.updated_by = user
    layout.save()
    _snapshot(layout, user, f'Restored version {number}')
    return layout


def draw(design: dict, variables: dict, mode: str = 'light', trailer_html: str = '') -> str:
    """The HTML of a design with the given variables and the company values filled in."""
    context = {str(key): value for key, value in (variables or {}).items() if value is not None}
    context.update(company_context())
    return render_layout(design, context, mode=mode, trailer_html=trailer_html)


def sample_variables(template) -> dict:
    """Placeholder values for a preview: each of the template's variables shown as [name]."""
    return {str(name).strip('{} '): f'[{str(name).strip("{} ")}]' for name in (template.available_variables or [])} if template else {}


def active_layout(template):
    """The template's design when it has one turned on, else None (the company-wide Email Design is used)."""
    layout = EmailLayout.objects.filter(template=template, is_active=True).first()
    return layout
