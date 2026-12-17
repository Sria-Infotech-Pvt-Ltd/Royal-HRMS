"""The email builder's engine: safe drawing of block designs, saving with versions, previews, and real sends using a template's own design."""
from __future__ import annotations

from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.mail import get_connection
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.email_blocks import render_layout
from apps.accounts.email_blocks_safe import clean_rich_text, safe_link
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import Company, EmailLayout, EmailTemplate
from apps.accounts.services_email_layout import LayoutError, restore_version, save_layout, starter_layout, validate_design
from apps.accounts.utils import send_template_email

SMTP = 'apps.accounts.utils._get_smtp_connection'


def outbox_connection():
    return (get_connection('django.core.mail.backends.locmem.EmailBackend'), 'hr@test.invalid', None)


def design(*blocks, **settings):
    return {'settings': settings, 'blocks': [{'id': f'b{i}', 'type': kind, 'props': props} for i, (kind, props) in enumerate(blocks, 1)]}


class SafetyTests(TestCase):
    def test_rich_text_keeps_only_allowed_tags_and_safe_links(self):
        html = clean_rich_text('<p onclick="x()">Hi <b>there</b><script>alert(1)</script> <a href="javascript:alert(1)">bad</a> <a href="https://ok.example">ok</a></p>')
        self.assertNotIn('<script', html)
        self.assertNotIn('onclick', html)
        self.assertNotIn('javascript:', html)
        self.assertIn('href="https://ok.example"', html)
        self.assertIn('<b>there</b>', html)

    def test_an_unclosed_tag_is_closed(self):
        self.assertEqual(clean_rich_text('<p><b>open'), '<p><b>open</b></p>')

    def test_links_must_use_a_safe_scheme(self):
        self.assertEqual(safe_link('javascript:alert(1)'), '#')
        self.assertEqual(safe_link('https://example.com/a'), 'https://example.com/a')
        self.assertEqual(safe_link('mailto:hr@example.com'), 'mailto:hr@example.com')


class RenderTests(TestCase):
    def render(self, blocks, context=None, **kwargs):
        return render_layout(design(*blocks), context or {'company_name': 'Test Co'}, **kwargs)

    def test_variables_are_filled_in_and_escaped(self):
        html = self.render([('heading', {'text': 'Hi {employee_name}'})], {'employee_name': '<img src=x onerror=1>', 'company_name': 'Test Co'})
        self.assertIn('Hi &lt;img src=x onerror=1&gt;', html)
        self.assertNotIn('<img src=x', html)

    def test_a_variable_cannot_turn_a_button_into_a_javascript_link(self):
        html = self.render([('button', {'label': 'Go', 'url': '{link}'})], {'link': 'javascript:alert(1)', 'company_name': 'x'})
        self.assertNotIn('javascript:', html)
        self.assertIn('href="#"', html)

    def test_a_real_link_variable_works(self):
        html = self.render([('button', {'label': 'Activate', 'url': '{link}', 'bg': '#c2410c'})], {'link': 'https://aira.example/activate/1/?a=1&b=2', 'company_name': 'x'})
        self.assertIn('https://aira.example/activate/1/?a=1&amp;b=2', html)
        self.assertIn('#c2410c', html)

    def test_bad_colours_and_sizes_fall_back_instead_of_reaching_the_html(self):
        html = self.render([('heading', {'text': 'x', 'color': 'red;background:url(x)', 'size': 'huge'}), ('spacer', {'height': 99999})])
        self.assertNotIn('url(x)', html)
        self.assertIn('height="120"', html)

    def test_images_must_be_https(self):
        self.assertNotIn('<img', self.render([('image', {'url': 'http://insecure.example/a.png'})]))
        self.assertIn('<img', self.render([('image', {'url': 'https://secure.example/a.png', 'width': 50})]))

    def test_columns_details_callout_footer_and_header_draw(self):
        html = self.render([
            ('header', {'logo_position': 'center', 'show_name': True}), ('columns', {'ratio': '33-67', 'left': '<b>A</b>', 'right': 'B'}),
            ('details', {'rows': [{'label': 'ID', 'value': '{id}'}]}), ('callout', {'text': 'Note', 'tone': 'warning'}),
            ('footer', {'note': 'Thanks'}), ('divider', {}),
        ], {'company_name': 'Test Co', 'company_address': '1 Main Rd', 'company_website': 'https://x.example', 'id': 'E42', 'company_logo': 'https://x.example/l.png'})
        for needle in ('align="center"', 'width="33%"', 'E42', '#d97706', '1 Main Rd', 'Thanks', 'Test Co'):
            self.assertIn(needle, html)

    def test_dark_mode_uses_the_dark_colours_and_real_mail_carries_both(self):
        blocks = [('text', {'html': 'Hi'})]
        self.assertIn('background:#0f172a', self.render(blocks, mode='dark'))
        light = self.render(blocks)
        self.assertIn('prefers-color-scheme:dark', light)
        self.assertIn('max-width:520px', light)

    def test_unknown_blocks_and_junk_are_skipped(self):
        self.assertIn('Test Co', render_layout({'blocks': [{'type': 'nope'}, 5, {'type': 'footer', 'props': {}}]}, {'company_name': 'Test Co'}))
        self.assertIn('<table', render_layout('garbage', {}))


class ValidationTests(TestCase):
    def test_unknown_types_bad_links_and_too_many_blocks_are_refused(self):
        with self.assertRaises(LayoutError):
            validate_design(design(('video', {})))
        with self.assertRaises(LayoutError):
            validate_design(design(('button', {'label': 'x', 'url': 'javascript:alert(1)'})))
        with self.assertRaises(LayoutError):
            validate_design({'blocks': [{'type': 'spacer'}] * 61})
        with self.assertRaises(LayoutError):
            validate_design('nope')

    def test_a_placeholder_link_and_cleaned_text_are_accepted(self):
        clean = validate_design(design(('button', {'label': 'x', 'url': '{reset_link}'}), ('text', {'html': 'a<script>x</script>'})))
        self.assertNotIn('<script', clean['blocks'][1]['props']['html'])


class SaveAndSendTests(TestCase):
    def setUp(self):
        cache.clear()
        Company.objects.create(company_name='Test Co', address='1 Main Rd', city='Pune')
        self.template = EmailTemplate.objects.create(name='layout_t', display_name='Layout T', subject='Hello {employee_name}',
                                                     body='<p>Dear {employee_name}</p>', available_variables=['employee_name'])
        self.user = make_user('layout_admin@example.com', employee_id='LA1')

    def test_each_save_is_a_version_and_an_old_one_can_be_restored(self):
        first = save_layout(self.template, starter_layout(self.template), True, self.user, 'first')
        second = save_layout(self.template, design(('heading', {'text': 'Changed'})), True, self.user)
        self.assertEqual((first.pk, second.version), (second.pk, 2))
        self.assertEqual(second.versions.count(), 2)
        restore_version(second, 1, self.user)
        second.refresh_from_db()
        self.assertEqual(second.version, 3)
        self.assertEqual(second.data['blocks'][1]['props']['text'], 'Hello {employee_name}')

    def test_a_template_with_an_active_design_is_sent_in_that_design(self):
        save_layout(self.template, design(('heading', {'text': 'Custom hello {employee_name}'}), ('footer', {})), True, self.user)
        with mock.patch(SMTP, outbox_connection):
            send_template_email('person@example.com', 'layout_t', {'employee_name': 'Asha'})
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn('Custom hello Asha', html)
        self.assertNotIn('Dear Asha', html)
        self.assertEqual(mail.outbox[0].subject, 'Hello Asha')

    def test_a_design_that_is_switched_off_leaves_the_template_as_it_was(self):
        save_layout(self.template, design(('heading', {'text': 'Custom'})), False, self.user)
        with mock.patch(SMTP, outbox_connection):
            send_template_email('person@example.com', 'layout_t', {'employee_name': 'Asha'})
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn('Dear Asha', html)
        self.assertNotIn('Custom', html)


class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.template = EmailTemplate.objects.create(name='api_t', display_name='Api T', subject='S', body='<p>B</p>', available_variables=['x'])
        role = make_role('layout_api_admin', permission_codenames=['settings.edit'])
        self.admin = make_user('layout_api@example.com', employee_id='LP1', role=role)
        self.plain = make_user('layout_plain@example.com', employee_id='LP2')
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)
        self.url = f'/api/settings/email-templates/{self.template.pk}/layout/'

    def test_get_returns_a_starter_design_before_anything_is_saved(self):
        data = self.client.get(self.url).data['data']
        self.assertFalse(data['has_layout'])
        self.assertEqual([block['type'] for block in data['data']['blocks']], ['header', 'heading', 'text', 'footer'])

    def test_put_saves_validates_and_lists_versions(self):
        good = {'data': design(('heading', {'text': 'Hi'})), 'is_active': True, 'note': 'v1'}
        self.assertEqual(self.client.put(self.url, good, format='json').status_code, 200)
        self.assertEqual(self.client.put(self.url, {'data': design(('button', {'url': 'javascript:1'}))}, format='json').status_code, 400)
        versions = self.client.get(self.url + 'versions/').data['data']
        self.assertEqual((versions['current'], len(versions['versions'])), (1, 1))
        self.assertTrue(EmailLayout.objects.get(template=self.template).is_active)

    def test_preview_draws_the_draft_with_sample_variables_and_dark_mode(self):
        body = {'template_id': self.template.pk, 'data': design(('heading', {'text': 'Hi {x}'}))}
        html = self.client.post('/api/settings/email-templates/layout-preview/', body, format='json').data['data']['html']
        self.assertIn('Hi [x]', html)
        dark = self.client.post('/api/settings/email-templates/layout-preview/', {**body, 'mode': 'dark'}, format='json').data['data']['html']
        self.assertIn('background:#0f172a', dark)

    def test_restore_endpoint_brings_back_an_old_version(self):
        self.client.put(self.url, {'data': design(('heading', {'text': 'One'})), 'is_active': True}, format='json')
        self.client.put(self.url, {'data': design(('heading', {'text': 'Two'})), 'is_active': True}, format='json')
        restored = self.client.post(self.url + 'versions/1/restore/', {}, format='json')
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.data['data']['data']['blocks'][0]['props']['text'], 'One')

    def test_only_people_who_manage_settings_can_use_it(self):
        other = APIClient()
        other.force_authenticate(user=self.plain)
        self.assertEqual(other.get(self.url).status_code, 403)
        self.assertEqual(other.put(self.url, {'data': design()}, format='json').status_code, 403)
        self.assertEqual(APIClient().get(self.url).status_code, 401)
