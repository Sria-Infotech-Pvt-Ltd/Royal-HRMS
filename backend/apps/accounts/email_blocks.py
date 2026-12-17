"""Draws a block-built email design (EmailLayout.data) as mail HTML: table based, inline styles, so it works in Outlook and Gmail.

The same function serves the builder's live preview and every real send, so what HR sees is what is delivered. Values filled in from
the template's variables are escaped; colours, sizes and links are checked in email_blocks_safe before they reach the HTML.

A design is {"settings": {...}, "blocks": [{"id", "type", "props": {...}}]}. Block types: BLOCK_TYPES.
"""
from html import escape

from apps.accounts.email_blocks_safe import choice, clean_rich_text, colour, number, safe_link

FONTS = {
    'sans': "-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif",
    'serif': "Georgia,'Times New Roman',serif",
    'mono': "'Courier New',Courier,monospace",
}
DEFAULT_SETTINGS = {
    'width': 600, 'font': 'sans', 'radius': 16, 'accent': '#4f46e5',
    'page_bg': '#eef0f7', 'content_bg': '#ffffff', 'text_color': '#1f2937',
    'dark_page_bg': '#0f172a', 'dark_content_bg': '#1e293b', 'dark_text_color': '#e5e7eb',
}
BLOCK_TYPES = ('header', 'heading', 'text', 'image', 'button', 'details', 'divider', 'spacer', 'columns', 'callout', 'footer')
MAX_BLOCKS = 60
ALIGNS = ('left', 'center', 'right')
HEADING_SIZES = {'sm': 18, 'md': 22, 'lg': 28, 'xl': 34}
LOGO_HEIGHTS = {'small': 32, 'medium': 40, 'large': 56}
TONES = {'info': ('#eef2ff', None), 'success': ('#ecfdf5', '#059669'), 'warning': ('#fffbeb', '#d97706')}


def normalise_settings(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_SETTINGS)
    for key in ('accent', 'page_bg', 'content_bg', 'text_color', 'dark_page_bg', 'dark_content_bg', 'dark_text_color'):
        out[key] = colour(raw.get(key), DEFAULT_SETTINGS[key])
    out['width'] = number(raw.get('width'), 480, 700, DEFAULT_SETTINGS['width'])
    out['radius'] = number(raw.get('radius'), 0, 32, DEFAULT_SETTINGS['radius'])
    out['font'] = choice(raw.get('font'), FONTS, DEFAULT_SETTINGS['font'])
    return out


def _fill(text, context: dict) -> str:
    """Substitute {variables}; the values are escaped, the surrounding text is left for the caller to escape or clean."""
    text = str(text or '')
    for key, value in context.items():
        text = text.replace('{' + key + '}', escape(str(value), quote=True))
    return text


def _plain(text, context: dict) -> str:
    """Typed text with variables filled in: the typed part is escaped and the values are escaped too."""
    text = str(text or '')
    for key, value in context.items():
        text = text.replace('{' + key + '}', '\x00' + key + '\x00')
    text = escape(text, quote=False)
    for key, value in context.items():
        text = text.replace('\x00' + key + '\x00', escape(str(value), quote=True))
    return text


def _rich(html, context: dict) -> str:
    """Rich text: variables are filled in first (their values escaped), then only the allowed tags are kept."""
    return clean_rich_text(_fill(html, context))


def _link(value, context: dict) -> str:
    raw = str(value or '')
    for key, filled in context.items():
        raw = raw.replace('{' + key + '}', str(filled))
    return escape(safe_link(raw), quote=True)


def _row(inner: str, props: dict, style: dict, pad_y: int = 12, pad_x: int = 40) -> str:
    background = colour(props.get('bg'), '')
    bg_attr = f' bgcolor="{background}"' if background else ''
    bg_style = f'background:{background};' if background else ''
    return (f'<tr><td{bg_attr} class="em-text" style="{bg_style}padding:{number(props.get("pad_y"), 0, 80, pad_y)}px '
            f'{number(props.get("pad_x"), 0, 80, pad_x)}px;font-family:{FONTS[style["font"]]};color:{style["text_color"]};">{inner}</td></tr>')


def _text_colour(props: dict, style: dict) -> str:
    return colour(props.get('color'), style['text_color'])


def _heading(props, style, context):
    size = HEADING_SIZES[choice(props.get('size'), HEADING_SIZES, 'lg')]
    align = choice(props.get('align'), ALIGNS, 'left')
    return _row(f'<div style="font-size:{size}px;line-height:1.25;font-weight:700;text-align:{align};color:{_text_colour(props, style)};">'
                f'{_plain(props.get("text"), context)}</div>', props, style)


def _text(props, style, context):
    align = choice(props.get('align'), ALIGNS, 'left')
    size = number(props.get('size'), 12, 22, 15)
    return _row(f'<div style="font-size:{size}px;line-height:1.7;text-align:{align};color:{_text_colour(props, style)};">'
                f'{_rich(props.get("html"), context)}</div>', props, style)


def _image(props, style, context):
    source = str(props.get('url') or '')
    for key, value in context.items():
        source = source.replace('{' + key + '}', str(value))
    if not source.lower().startswith('https://'):
        return ''
    width = number(props.get('width'), 10, 100, 100)
    align = choice(props.get('align'), ALIGNS, 'center')
    image = (f'<img src="{escape(source, quote=True)}" alt="{_plain(props.get("alt"), context)}" width="{width}%" '
             f'style="display:inline-block;width:{width}%;max-width:100%;height:auto;border:0;border-radius:{number(props.get("radius"), 0, 40, 0)}px;" />')
    if props.get('link'):
        image = f'<a href="{_link(props.get("link"), context)}">{image}</a>'
    return _row(f'<div style="text-align:{align};">{image}</div>', props, style)


def _button(props, style, context):
    background = colour(props.get('bg'), style['accent'])
    align = 'center' if props.get('full_width') else choice(props.get('align'), ALIGNS, 'center')
    width = 'width:100%;' if props.get('full_width') else ''
    radius = number(props.get('radius'), 0, 40, 10)
    button = (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="{align}" style="{width}"><tr>'
              f'<td align="center" bgcolor="{background}" style="background:{background};border-radius:{radius}px;">'
              f'<a href="{_link(props.get("url"), context)}" style="display:block;padding:14px 34px;font-size:15px;font-weight:600;'
              f'color:{colour(props.get("color"), "#ffffff")};text-decoration:none;border-radius:{radius}px;">{_plain(props.get("label"), context)}</a>'
              f'</td></tr></table>')
    return _row(button, props, style, pad_y=16)


def _details(props, style, context):
    tint = colour(props.get('tint'), '#f5f6ff')
    rows = props.get('rows') if isinstance(props.get('rows'), list) else []
    lines = ''.join(
        f'<tr><td style="padding:10px 0;border-bottom:1px solid #e5e7eb;font-size:13px;color:#6b7280;width:42%;">{_plain(row.get("label"), context)}</td>'
        f'<td style="padding:10px 0;border-bottom:1px solid #e5e7eb;font-size:14px;font-weight:600;">{_plain(row.get("value"), context)}</td></tr>'
        for row in rows[:20] if isinstance(row, dict))
    card = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{tint}" style="background:{tint};'
            f'border-radius:12px;"><tr><td style="padding:6px 22px;color:#1f2937;"><table role="presentation" width="100%" cellpadding="0" '
            f'cellspacing="0" border="0">{lines}</table></td></tr></table>')
    return _row(card, props, style)


def _divider(props, style, context):
    line = f'<div style="height:{number(props.get("thickness"), 1, 8, 1)}px;line-height:1px;font-size:1px;background:{colour(props.get("color"), "#e5e7eb")};">&nbsp;</div>'
    return _row(line, props, style, pad_y=10)


def _spacer(props, style, context):
    height = number(props.get('height'), 4, 120, 24)
    return f'<tr><td height="{height}" style="height:{height}px;line-height:{height}px;font-size:1px;">&nbsp;</td></tr>'


def _columns(props, style, context):
    left, right = {'50-50': (50, 50), '33-67': (33, 67), '67-33': (67, 33)}[choice(props.get('ratio'), ('50-50', '33-67', '67-33'), '50-50')]
    size = number(props.get('size'), 12, 20, 14)

    def cell(width: int, html) -> str:
        return (f'<td class="em-col" valign="top" width="{width}%" style="width:{width}%;font-size:{size}px;line-height:1.7;padding:0 8px;">'
                f'{_rich(html, context)}</td>')

    return _row(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
                f'{cell(left, props.get("left"))}{cell(right, props.get("right"))}</tr></table>', props, style)


def _callout(props, style, context):
    tint, bar = TONES[choice(props.get('tone'), TONES, 'info')]
    bar = bar or style['accent']
    box = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td bgcolor="{tint}" '
           f'style="background:{tint};border-left:4px solid {bar};border-radius:8px;padding:14px 18px;font-size:14px;line-height:1.6;color:#1f2937;">'
           f'{_plain(props.get("text"), context)}</td></tr></table>')
    return _row(box, props, style)


def _header(props, style, context):
    position = choice(props.get('logo_position'), ALIGNS, 'left')
    logo = str(context.get('company_logo') or '')
    name = f'<span style="font-size:20px;font-weight:700;color:{_text_colour(props, style)};">{escape(str(context.get("company_name") or ""))}</span>'
    if logo.lower().startswith('https://') or logo.lower().startswith('http://'):
        height = LOGO_HEIGHTS[choice(props.get('logo_size'), LOGO_HEIGHTS, 'medium')]
        image = f'<img src="{escape(logo, quote=True)}" alt="" height="{height}" style="display:block;height:{height}px;max-width:240px;border:0;" />'
        cells = f'<td valign="middle">{image}</td>' + (f'<td valign="middle" style="padding-left:12px;">{name}</td>' if props.get('show_name') else '')
    else:
        cells = f'<td valign="middle">{name}</td>'
    return _row(f'<table role="presentation" align="{position}" cellpadding="0" cellspacing="0" border="0"><tr>{cells}</tr></table>',
                props, style, pad_y=24)


def _footer(props, style, context):
    align = choice(props.get('align'), ALIGNS, 'left')
    parts = [f'<div style="font-weight:600;">{escape(str(context.get("company_name") or ""))}</div>']
    details = [escape(str(context.get(key) or '')) for key, flag in (('company_address', 'show_address'), ('company_website', 'show_website'))
               if props.get(flag, True) and context.get(key)]
    if details:
        parts.append(f'<div style="margin-top:6px;">{" &nbsp;·&nbsp; ".join(details)}</div>')
    if props.get('note'):
        parts.append(f'<div style="margin-top:12px;">{_plain(props.get("note"), context)}</div>')
    return _row(f'<div style="font-size:12px;line-height:1.6;text-align:{align};color:#6b7280;">{"".join(parts)}</div>', props, style, pad_y=22)


_RENDERERS = {'header': _header, 'heading': _heading, 'text': _text, 'image': _image, 'button': _button, 'details': _details,
              'divider': _divider, 'spacer': _spacer, 'columns': _columns, 'callout': _callout, 'footer': _footer}


def render_layout(data: dict, context: dict, mode: str = 'light', trailer_html: str = '') -> str:
    """The mail HTML of a design. context: the template's variables plus company_name, company_logo, company_address, company_website.
    mode 'dark' draws the dark colours (the preview); real mail carries both and lets the reader's mail app choose. trailer_html is
    added after the last block, inside the card."""
    data = data if isinstance(data, dict) else {}
    settings = normalise_settings(data.get('settings'))
    is_dark = mode == 'dark'
    style = {
        'font': settings['font'], 'accent': settings['accent'],
        'text_color': settings['dark_text_color'] if is_dark else settings['text_color'],
    }
    page_bg = settings['dark_page_bg'] if is_dark else settings['page_bg']
    card_bg = settings['dark_content_bg'] if is_dark else settings['content_bg']
    blocks = data.get('blocks') if isinstance(data.get('blocks'), list) else []
    rows = ''.join(
        _RENDERERS[block['type']](block.get('props') if isinstance(block.get('props'), dict) else {}, style, context)
        for block in blocks[:MAX_BLOCKS] if isinstance(block, dict) and block.get('type') in _RENDERERS)
    trailer = f'<tr><td style="padding:0 40px 24px;">{trailer_html}</td></tr>' if trailer_html else ''
    return f"""<style>
@media (max-width:520px){{.em-col{{display:block!important;width:100%!important;padding:8px 0!important}}}}
@media (prefers-color-scheme:dark){{.em-page{{background:{settings['dark_page_bg']}!important}}.em-card{{background:{settings['dark_content_bg']}!important}}.em-text{{color:{settings['dark_text_color']}!important}}}}
</style>
<table role="presentation" class="em-page" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{page_bg}" style="background:{page_bg};">
<tr><td align="center" style="padding:28px 12px;">
  <table role="presentation" class="em-card" width="{settings['width']}" cellpadding="0" cellspacing="0" border="0" bgcolor="{card_bg}"
         style="width:100%;max-width:{settings['width']}px;background:{card_bg};border-radius:{settings['radius']}px;overflow:hidden;">
    {rows}{trailer}
  </table>
</td></tr>
</table>
"""
