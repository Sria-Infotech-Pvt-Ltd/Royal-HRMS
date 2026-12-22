from rest_framework import serializers

from apps.accounts.email_layouts import DEFAULT_THEME, HEADER_STYLES, HEX_COLOR, LOGO_POSITIONS, LOGO_SIZES, DesignTheme
from apps.accounts.models import EmailDesign
from apps.accounts.services_email_design import image_url


def _hex(value: str) -> str:
    if not HEX_COLOR.match(value or ''):
        raise serializers.ValidationError('Use a colour like #4f46e5 (a # and six hex digits).')
    return value.lower()


class EmailDesignSerializer(serializers.ModelSerializer):
    accent_color = serializers.CharField(max_length=7)
    hero_color = serializers.CharField(max_length=7)
    footer_note = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')
    logo_position = serializers.ChoiceField(choices=LOGO_POSITIONS, required=False, default=DEFAULT_THEME.logo_position)
    logo_size = serializers.ChoiceField(choices=list(LOGO_SIZES), required=False, default=DEFAULT_THEME.logo_size)
    header_style = serializers.ChoiceField(choices=HEADER_STYLES, required=False, default=DEFAULT_THEME.header_style)
    show_company_name = serializers.BooleanField(required=False, default=DEFAULT_THEME.show_company_name)
    show_header_divider = serializers.BooleanField(required=False, default=DEFAULT_THEME.show_header_divider)
    banner_url = serializers.SerializerMethodField()
    footer_url = serializers.SerializerMethodField()

    class Meta:
        model = EmailDesign
        fields = ['accent_color', 'hero_color', 'show_title_band', 'footer_note', 'logo_position', 'logo_size', 'header_style',
                  'show_company_name', 'show_header_divider', 'banner_url', 'footer_url', 'updated_at']
        read_only_fields = ['updated_at']

    def get_banner_url(self, row) -> str | None:
        return image_url(row.banner_image) or None

    def get_footer_url(self, row) -> str | None:
        return image_url(row.footer_image) or None

    def validate_accent_color(self, value: str) -> str:
        return _hex(value)

    def validate_hero_color(self, value: str) -> str:
        return _hex(value)

    def validate_footer_note(self, value: str) -> str:
        return ' '.join(value.split())   # one line: no line breaks or runs of spaces in a mail footer

    def to_theme(self) -> DesignTheme:
        data = self.validated_data
        return DesignTheme(accent=data['accent_color'], hero=data['hero_color'], show_band=data['show_title_band'],
                           footer_note=data['footer_note'], logo_position=data['logo_position'], logo_size=data['logo_size'],
                           header_style=data['header_style'], show_company_name=data['show_company_name'],
                           show_header_divider=data['show_header_divider'])


class EmailDesignPreviewSerializer(EmailDesignSerializer):
    """The unsaved draft the screen is showing, plus an optional real template to preview it with."""
    template_id = serializers.IntegerField(required=False, allow_null=True)

    class Meta(EmailDesignSerializer.Meta):
        fields = EmailDesignSerializer.Meta.fields + ['template_id']


def default_design_data() -> dict:
    return {'accent_color': DEFAULT_THEME.accent, 'hero_color': DEFAULT_THEME.hero, 'show_title_band': DEFAULT_THEME.show_band,
            'footer_note': '', 'logo_position': DEFAULT_THEME.logo_position, 'logo_size': DEFAULT_THEME.logo_size,
            'header_style': DEFAULT_THEME.header_style, 'show_company_name': DEFAULT_THEME.show_company_name,
            'show_header_divider': DEFAULT_THEME.show_header_divider, 'banner_url': None, 'footer_url': None, 'updated_at': None}
