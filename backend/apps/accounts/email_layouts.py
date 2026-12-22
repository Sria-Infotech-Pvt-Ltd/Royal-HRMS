"""
Premium HTML shell for outgoing mail, plus the small building blocks (button, details card, callout) template authors use.

Email clients ignore most modern CSS, so this is table based with inline styles only, and every gradient has a plain
background colour fallback. utils._company_email_wrapper() delegates to premium_email_wrapper(), so every outgoing mail uses this one design.
"""
import re
from dataclasses import dataclass
from html import escape

BRAND = '#4f46e5'
BRAND_DARK = '#1e1b4b'
INK = '#1f2937'
MUTED = '#6b7280'
LINE = '#e5e7eb'
FONT = "-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif"

DEFAULT_FOOTER_NOTE = 'This is an automated message. It may contain confidential information meant only for the person it was sent to.'
HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')

LOGO_POSITIONS = ('left', 'center', 'right')
LOGO_SIZES = {'small': (32, 140), 'medium': (40, 200), 'large': (56, 260)}   # height, max width in px
HEADER_STYLES = ('white', 'tinted', 'accent', 'dark')


@dataclass(frozen=True)
class DesignTheme:
    """What an administrator can change about the mail design (stored in accounts.EmailDesign; defaults are the built-in look)."""
    accent: str = BRAND
    hero: str = BRAND_DARK
    show_band: bool = True
    footer_note: str = ''
    logo_position: str = 'left'          # left | center | right
    logo_size: str = 'medium'            # small | medium | large
    header_style: str = 'white'          # white | tinted | accent | dark
    show_company_name: bool = False      # company name beside the logo
    show_header_divider: bool = False    # thin line under the header
    banner_url: str = ''                 # a picture across the top; replaces the logo header
    footer_url: str = ''                 # a picture along the bottom; replaces the footer text


DEFAULT_THEME = DesignTheme()


def _lighten(colour: str, amount: float = 0.35) -> str:
    """Mix a #rrggbb colour towards white, for the second stop of a gradient."""
    channels = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(c + (255 - c) * amount):02x}' for c in channels)


_BARE_P = re.compile(r'<p(?![^>]*\bstyle=)([^>]*)>', re.IGNORECASE)
_BARE_A = re.compile(r'<a(?![^>]*\bstyle=)([^>]*)>', re.IGNORECASE)
_BARE_H = re.compile(r'<(h[1-3])(?![^>]*\bstyle=)([^>]*)>', re.IGNORECASE)


def _style_bare_tags(body: str, accent: str = BRAND) -> str:
    """Give unstyled <p>, <a> and <h1-3> in a database template body the house typography (tags that already carry a style are left alone)."""
    body = _BARE_P.sub(rf'<p style="margin:0 0 16px;font-size:15px;line-height:1.7;color:{INK};"\1>', body)
    body = _BARE_A.sub(rf'<a style="color:{accent};text-decoration:underline;"\1>', body)
    return _BARE_H.sub(rf'<\1 style="margin:0 0 14px;font-size:20px;line-height:1.35;color:{INK};"\2>', body)


def email_button(label: str, url: str, accent: str = BRAND) -> str:
    """A bulletproof call-to-action button (a table cell, so it renders in Outlook too)."""
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="margin:28px auto;"><tr>'
        f'<td align="center" bgcolor="{accent}" style="border-radius:10px;">'
        f'<a href="{escape(url, quote=True)}" style="display:inline-block;padding:14px 34px;font-family:{FONT};font-size:15px;'
        f'font-weight:600;color:#ffffff;text-decoration:none;border-radius:10px;">{escape(label)}</a>'
        '</td></tr></table>'
    )


def email_info_card(rows: list[tuple[str, str]], tint: str = '#f5f6ff') -> str:
    """A tidy label/value card, for example employee ID, joining date, reporting manager."""
    lines = ''.join(
        f'<tr><td style="padding:10px 0;border-bottom:1px solid {LINE};font-size:13px;color:{MUTED};width:42%;">{escape(label)}</td>'
        f'<td style="padding:10px 0;border-bottom:1px solid {LINE};font-size:14px;font-weight:600;color:{INK};">{escape(value)}</td></tr>'
        for label, value in rows
    )
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{tint}" '
        f'style="margin:8px 0 20px;background:{tint};border-radius:12px;"><tr><td style="padding:6px 22px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{lines}</table></td></tr></table>'
    )


def email_callout(text: str, tone: str = 'info', accent: str = BRAND, tint: str = '#eef2ff') -> str:
    """A highlighted note. tone is info, success or warning."""
    colours = {'info': (tint, accent), 'success': ('#ecfdf5', '#059669'), 'warning': ('#fffbeb', '#d97706')}
    background, accent = colours.get(tone, colours['info'])
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 20px;">'
        f'<tr><td bgcolor="{background}" style="background:{background};border-left:4px solid {accent};border-radius:8px;'
        f'padding:14px 18px;font-size:14px;line-height:1.6;color:{INK};">{escape(text)}</td></tr></table>'
    )


def _header_background(theme: DesignTheme) -> tuple[str, str]:
    """(background colour, text colour on it) for the chosen header style."""
    if theme.header_style == 'accent':
        return theme.accent, '#ffffff'
    if theme.header_style == 'dark':
        return theme.hero, '#ffffff'
    if theme.header_style == 'tinted':
        return _lighten(theme.accent, 0.92), BRAND_DARK
    return '#ffffff', BRAND_DARK


def _logo_image(company_name: str, logo_url: str, theme: DesignTheme, on_colour: bool) -> str:
    height, max_width = LOGO_SIZES.get(theme.logo_size, LOGO_SIZES['medium'])
    image = (f'<img src="{escape(logo_url, quote=True)}" alt="{escape(company_name)}" height="{height}" '
             f'style="display:block;height:{height}px;max-width:{max_width}px;border:0;" />')
    if not on_colour:
        return image
    # On a coloured header the logo sits on a white chip, so a dark or non-transparent logo stays readable.
    return f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td bgcolor="#ffffff" style="background:#ffffff;border-radius:10px;padding:6px 10px;">{image}</td></tr></table>'


def _picture_row(url: str, alt: str) -> str:
    return (f'<tr><td style="padding:0;line-height:0;font-size:0;"><img src="{escape(url, quote=True)}" alt="{escape(alt)}" width="600" '
            f'style="display:block;width:100%;max-width:600px;height:auto;border:0;" /></td></tr>')


def _header(company_name: str, logo_url: str, theme: DesignTheme = DEFAULT_THEME) -> str:
    if theme.banner_url:
        return _picture_row(theme.banner_url, company_name)
    background, text = _header_background(theme)
    on_colour = theme.header_style in ('accent', 'dark')
    name_html = (f'<span style="font-size:{18 if logo_url else 20}px;font-weight:700;letter-spacing:-0.2px;color:{text};">'
                 f'{escape(company_name)}</span>')
    cells = []
    if logo_url:
        cells.append(f'<td valign="middle">{_logo_image(company_name, logo_url, theme, on_colour)}</td>')
        if theme.show_company_name:
            cells.append(f'<td valign="middle" style="padding-left:12px;">{name_html}</td>')
    else:
        cells.append(f'<td valign="middle">{name_html}</td>')
    position = theme.logo_position if theme.logo_position in LOGO_POSITIONS else 'left'
    border = f'border-bottom:1px solid {LINE};' if theme.show_header_divider else ''
    return (f'<tr><td align="{position}" bgcolor="{background}" style="background:{background};{border}padding:26px 40px 22px;text-align:{position};">'
            f'<table role="presentation" align="{position}" cellpadding="0" cellspacing="0" border="0"><tr>{"".join(cells)}</tr></table></td></tr>')


def _hero(heading: str, theme: DesignTheme) -> str:
    if not heading or not theme.show_band:
        return ''
    return (
        f'<tr><td bgcolor="{theme.hero}" style="background:{theme.hero};background-image:linear-gradient(135deg,{theme.hero} 0%,{theme.accent} 100%);'
        f'padding:34px 40px;"><div style="font-size:26px;line-height:1.25;font-weight:700;color:#ffffff;letter-spacing:-0.3px;">'
        f'{escape(heading)}</div></td></tr>'
    )


def _footer(company_name: str, website: str, address: str, note: str, footer_url: str = '') -> str:
    if footer_url:
        return _picture_row(footer_url, company_name)
    # The registered address is added automatically. If the footer note already contains it (typed in by hand), print it once: the note wins.
    note_text = (note or '').lower()
    shown_address = '' if address and address.lower() in note_text else address
    details = ' &nbsp;·&nbsp; '.join(escape(part) for part in (shown_address, website) if part)
    details_row = f'<div style="margin-top:6px;">{details}</div>' if details else ''
    return (
        f'<tr><td bgcolor="#f9fafb" style="background:#f9fafb;border-top:1px solid {LINE};padding:24px 40px;font-size:12px;'
        f'line-height:1.6;color:{MUTED};"><div style="font-weight:600;color:{INK};">{escape(company_name)}</div>{details_row}'
        f'<div style="margin-top:12px;">{escape(note or DEFAULT_FOOTER_NOTE)}</div></td></tr>'
    )


def premium_email_wrapper(body: str, company_name: str, logo_url: str, website: str, address: str,
                          heading: str = '', preheader: str = '', theme: DesignTheme = DEFAULT_THEME) -> str:
    """Wrap a template body in the premium shell. heading adds the coloured title band; preheader is the grey preview line inboxes show."""
    name = company_name or 'Aira HRMS'
    # Stored template bodies carry the built-in indigo in their own buttons and callouts; follow the chosen accent there too.
    body = re.sub(re.escape(BRAND), theme.accent, body, flags=re.IGNORECASE)
    hidden = (f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;font-size:1px;line-height:1px;">{escape(preheader)}</div>'
              if preheader else '')
    return f"""{hidden}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#eef0f7" style="background:#eef0f7;">
<tr><td align="center" style="padding:36px 14px;font-family:{FONT};">
  <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff"
         style="width:100%;max-width:600px;background:#ffffff;border-radius:16px;overflow:hidden;box-shadow:0 8px 30px rgba(30,27,75,0.10);">
    <tr><td height="6" bgcolor="{theme.accent}" style="height:6px;line-height:6px;font-size:6px;background:{theme.accent};background-image:linear-gradient(90deg,{theme.accent} 0%,{_lighten(theme.accent)} 100%);">&nbsp;</td></tr>
    {_header(name, logo_url, theme)}
    {_hero(heading, theme)}
    <tr><td style="padding:34px 40px 30px;font-family:{FONT};font-size:15px;line-height:1.7;color:{INK};">{_style_bare_tags(body, theme.accent)}</td></tr>
    {_footer(name, website, address, theme.footer_note, theme.footer_url)}
  </table>
</td></tr>
</table>
"""

