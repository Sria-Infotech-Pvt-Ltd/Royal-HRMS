"""Settings > Email Design: saving, validation, permissions, the live preview, the test mail, and the design reaching real mails."""
from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.email_layouts import DEFAULT_THEME, premium_email_wrapper
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmailDesign, EmailTemplate
from apps.accounts.services_email_design import load_theme

DRAFT = {'accent_color': '#0f766e', 'hero_color': '#0b1f33', 'show_title_band': True, 'footer_note': 'Confidential HR mail.'}


def _login(client: APIClient, email: str):
    response = client.post(reverse('login'), {'email': email, 'password': 'TestPass123!'}, format='json')
    assert response.status_code == 200, response.data


class EmailDesignApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user('designAdmin@test.com', role=make_role('design_admin', permission_codenames=['settings.edit']),
                               password='TestPass123!')
        self.client = APIClient()
        _login(self.client, 'designAdmin@test.com')

    def test_without_a_saved_design_the_built_in_default_is_returned(self):
        data = self.client.get(reverse('email-design')).data['data']
        self.assertEqual((data['accent_color'], data['hero_color'], data['show_title_band']), ('#4f46e5', '#1e1b4b', True))
        self.assertIsNone(data['updated_at'])

    def test_save_creates_one_row_and_a_second_save_updates_it(self):
        self.assertEqual(self.client.put(reverse('email-design'), DRAFT, format='json').status_code, 200)
        self.client.put(reverse('email-design'), {**DRAFT, 'accent_color': '#AA0000'}, format='json')
        self.assertEqual(EmailDesign.objects.count(), 1)
        row = EmailDesign.objects.get()
        self.assertEqual(row.accent_color, '#aa0000')   # stored in lower case
        self.assertEqual(row.updated_by, self.admin)
        self.assertTrue(AuditLog.objects.filter(action='email_design_updated').exists())

    def test_bad_colours_are_refused(self):
        for bad in ('red', '#12345', '#gggggg', 'javascript:1', ''):
            response = self.client.put(reverse('email-design'), {**DRAFT, 'accent_color': bad}, format='json')
            self.assertEqual(response.status_code, 400, bad)
        self.assertFalse(EmailDesign.objects.exists())

    def test_footer_note_is_limited_and_kept_to_one_line(self):
        self.assertEqual(self.client.put(reverse('email-design'), {**DRAFT, 'footer_note': 'x' * 301}, format='json').status_code, 400)
        self.client.put(reverse('email-design'), {**DRAFT, 'footer_note': 'Line one\n\nline   two'}, format='json')
        self.assertEqual(EmailDesign.objects.get().footer_note, 'Line one line two')

    def test_reset_removes_the_saved_design(self):
        self.client.put(reverse('email-design'), DRAFT, format='json')
        self.assertEqual(self.client.delete(reverse('email-design')).status_code, 200)
        self.assertFalse(EmailDesign.objects.exists())
        self.assertEqual(load_theme(), DEFAULT_THEME)

    def test_people_without_settings_edit_are_refused_everywhere(self):
        other = APIClient()
        make_user('plain@test.com', role=make_role('plain_role', permission_codenames=[]), password='TestPass123!')
        _login(other, 'plain@test.com')
        for name in ('email-design', 'email-design-preview', 'email-design-test-send'):
            self.assertEqual(other.get(reverse(name)).status_code, 403, name)
            self.assertEqual(other.post(reverse(name), DRAFT, format='json').status_code, 403, name)
        self.assertEqual(other.put(reverse('email-design'), DRAFT, format='json').status_code, 403)
        self.assertEqual(other.delete(reverse('email-design')).status_code, 403)

    def test_signed_out_requests_are_refused(self):
        self.assertIn(APIClient().get(reverse('email-design')).status_code, (401, 403))


class EmailDesignPreviewTests(TestCase):
    def setUp(self):
        cache.clear()
        make_user('previewAdmin@test.com', role=make_role('preview_admin', permission_codenames=['settings.edit']), password='TestPass123!')
        self.client = APIClient()
        _login(self.client, 'previewAdmin@test.com')

    def test_preview_uses_the_unsaved_draft_and_saves_nothing(self):
        data = self.client.post(reverse('email-design-preview'), DRAFT, format='json').data['data']
        self.assertIn('#0f766e', data['html'])
        self.assertIn('Confidential HR mail.', data['html'])
        self.assertFalse(EmailDesign.objects.exists())

    def test_title_band_can_be_switched_off(self):
        html = self.client.post(reverse('email-design-preview'), {**DRAFT, 'show_title_band': False}, format='json').data['data']['html']
        self.assertNotIn('linear-gradient(135deg', html)

    def test_preview_of_a_real_template_fills_placeholders(self):
        template = EmailTemplate.objects.create(name='design_preview_t', display_name='T', subject='Hello {first_name}',
                                                body='<p>Dear {first_name}</p>', available_variables=['first_name'])
        data = self.client.post(reverse('email-design-preview'), {**DRAFT, 'template_id': template.pk}, format='json').data['data']
        self.assertEqual(data['subject'], 'Hello [first_name]')
        self.assertIn('Dear [first_name]', data['html'])

    def test_unknown_template_is_a_404(self):
        self.assertEqual(self.client.post(reverse('email-design-preview'), {**DRAFT, 'template_id': 999999}, format='json').status_code, 404)

    def test_preview_rejects_bad_colours(self):
        self.assertEqual(self.client.post(reverse('email-design-preview'), {**DRAFT, 'hero_color': 'blue'}, format='json').status_code, 400)


class EmailDesignTestSendTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user('sendAdmin@test.com', role=make_role('send_admin', permission_codenames=['settings.edit']),
                               password='TestPass123!')
        self.client = APIClient()
        _login(self.client, 'sendAdmin@test.com')

    def _send(self, body=None):
        message = mock.MagicMock()
        with mock.patch('apps.accounts.utils._get_smtp_connection', return_value=(object(), 'hr@example.com', None)), \
                mock.patch('apps.accounts.utils._build_message', return_value=message) as build:
            response = self.client.post(reverse('email-design-test-send'), body or DRAFT, format='json')
        return response, build, message

    def test_test_mail_goes_only_to_the_signed_in_user(self):
        response, build, message = self._send({**DRAFT, 'to': 'someone.else@example.com'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(build.call_args.kwargs['to'], ['sendAdmin@test.com'])
        message.send.assert_called_once()
        self.assertIn('#0f766e', build.call_args.kwargs['html_body'])

    def test_a_failed_send_is_reported_and_logged(self):
        from apps.accounts.models import EmailLog
        message = mock.MagicMock()
        message.send.side_effect = OSError('smtp down')
        with mock.patch('apps.accounts.utils._get_smtp_connection', return_value=(object(), 'hr@example.com', None)), \
                mock.patch('apps.accounts.utils._build_message', return_value=message):
            response = self.client.post(reverse('email-design-test-send'), DRAFT, format='json')
        self.assertEqual(response.status_code, 502)
        self.assertEqual(EmailLog.objects.filter(template_name='email_design_test', status=EmailLog.STATUS_FAILED).count(), 1)

    def test_test_mails_are_rate_limited_per_user(self):
        for _ in range(10):
            self.assertEqual(self._send()[0].status_code, 200)
        self.assertEqual(self._send()[0].status_code, 429)


class SavedDesignReachesRealMailTests(TestCase):
    def test_wrapper_follows_the_saved_design_including_stored_indigo(self):
        EmailDesign.objects.create(accent_color='#0f766e', hero_color='#0b1f33', show_title_band=True, footer_note='Our own footer.')
        from apps.accounts import utils
        html = utils._company_email_wrapper('<p>x</p><a style="background:#4F46E5">go</a>', 'Acme', '', '', '', heading='Hi')
        self.assertIn('#0f766e', html)
        self.assertNotIn('4f46e5', html.lower())
        self.assertIn('Our own footer.', html)

    def test_default_design_is_unchanged_when_nothing_is_saved(self):
        self.assertEqual(premium_email_wrapper('<p>x</p>', 'Acme', '', '', '', heading='Hi'),
                         premium_email_wrapper('<p>x</p>', 'Acme', '', '', '', heading='Hi', theme=DEFAULT_THEME))
        self.assertIn('#4f46e5', premium_email_wrapper('<p>x</p>', 'Acme', '', '', '', heading='Hi'))


class EmailShellPreviewTests(TestCase):
    """The template-picker previews use the saved design, not a screen-side copy."""

    def setUp(self):
        self.user = make_user('shell_preview@example.com', employee_id='SP1')
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_the_saved_accent_colour_shows_up_in_the_preview(self):
        EmailDesign.objects.create(accent_color='#c2410c', hero_color='#1e1b4b', show_title_band=True, footer_note='Saved footer note')
        response = self.client.post('/api/settings/email-templates/shell-preview/', {'body': '<p>Hello</p>', 'heading': 'Hi'}, format='json')
        self.assertEqual(response.status_code, 200)
        html = response.data['data']['html']
        self.assertIn('#c2410c', html)
        self.assertIn('Saved footer note', html)
        self.assertIn('<p', html)

    def test_it_needs_a_signed_in_user_and_a_text_body(self):
        self.assertEqual(APIClient().post('/api/settings/email-templates/shell-preview/', {'body': 'x'}, format='json').status_code, 401)
        self.assertEqual(self.client.post('/api/settings/email-templates/shell-preview/', {'body': 5}, format='json').status_code, 400)


class EmailHeaderOptionsTests(TestCase):
    """Logo position and size, header style, company name beside the logo, and the divider."""

    LOGO = 'https://example.com/logo.png'

    def header(self, **options) -> str:
        from apps.accounts.email_layouts import DesignTheme, _header
        return _header('Test Co', self.LOGO, DesignTheme(**options))

    def test_the_default_header_is_unchanged_in_spirit_left_medium_white(self):
        html = self.header()
        self.assertIn('align="left"', html)
        self.assertIn('height="40"', html)
        self.assertIn('background:#ffffff', html)
        self.assertNotIn('border-bottom', html)

    def test_position_follows_the_choice_and_falls_back_to_left(self):
        self.assertIn('align="center"', self.header(logo_position='center'))
        self.assertIn('text-align:right', self.header(logo_position='right'))
        self.assertIn('align="left"', self.header(logo_position='diagonal'))

    def test_size_changes_the_logo_height(self):
        self.assertIn('height="32"', self.header(logo_size='small'))
        self.assertIn('height="56"', self.header(logo_size='large'))

    def test_a_coloured_header_puts_the_logo_on_a_white_chip_with_light_text(self):
        html = self.header(header_style='accent', accent='#c2410c', show_company_name=True)
        self.assertIn('background:#c2410c', html)
        self.assertIn('border-radius:10px', html)
        self.assertIn('color:#ffffff', html)

    def test_company_name_beside_the_logo_and_the_divider_are_optional(self):
        self.assertNotIn('>Test Co</span>', self.header())
        self.assertIn('>Test Co</span>', self.header(show_company_name=True))
        self.assertIn('border-bottom:1px solid', self.header(show_header_divider=True))

    def test_without_a_logo_the_name_is_shown_in_the_chosen_position(self):
        from apps.accounts.email_layouts import DesignTheme, _header
        html = _header('Test Co', '', DesignTheme(logo_position='center'))
        self.assertIn('>Test Co</span>', html)
        self.assertIn('align="center"', html)

    def test_options_save_validate_and_reach_the_preview(self):
        admin = make_user('hdr_admin@example.com', employee_id='HA1', role=make_role('hdr_admin', permission_codenames=['settings.edit']))
        client = APIClient()
        client.force_authenticate(user=admin)
        bad = client.put(reverse('email-design'), {**DRAFT, 'logo_position': 'diagonal'}, format='json')
        self.assertEqual(bad.status_code, 400)
        good = {**DRAFT, 'logo_position': 'center', 'logo_size': 'large', 'header_style': 'dark', 'show_company_name': True, 'show_header_divider': True}
        self.assertEqual(client.put(reverse('email-design'), good, format='json').status_code, 200)
        row = EmailDesign.objects.first()
        self.assertEqual((row.logo_position, row.logo_size, row.header_style, row.show_company_name, row.show_header_divider),
                         ('center', 'large', 'dark', True, True))
        self.assertEqual(load_theme().logo_position, 'center')
        preview = client.post(reverse('email-design-preview'), good, format='json')
        self.assertEqual(preview.status_code, 200)
        self.assertIn('align="center"', preview.data['data']['html'])
