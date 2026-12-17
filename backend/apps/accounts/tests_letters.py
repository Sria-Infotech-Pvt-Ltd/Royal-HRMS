from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.letter_blocks import LetterError, normalise_data
from apps.accounts.letter_pdf import render_letter_pdf
from apps.accounts.letter_rich import rich_to_paragraphs
from apps.accounts.letter_text import fill_rich, fill_text
from apps.accounts.models import LetterPageDesign, LetterTemplate, User
from apps.accounts.services_letter import draw_pdf, employee_context, sample_context, save_template


class LetterTextTests(TestCase):
    def test_values_are_escaped(self):
        self.assertEqual(fill_text('Hi {name}', {'name': '<b>x</b>'}), 'Hi &lt;b&gt;x&lt;/b&gt;')
        self.assertIn('&lt;script&gt;', fill_rich('<p>{n}</p>', {'n': '<script>'}))

    def test_unknown_variable_is_left_visible(self):
        self.assertEqual(fill_text('{nope}', {}), '{nope}')

    def test_rich_text_becomes_paragraphs_and_list_items(self):
        items = rich_to_paragraphs('<p>One <b>two</b></p><ol><li>a</li><li>b</li></ol>')
        self.assertEqual([i['kind'] for i in items], ['p', 'li', 'li'])
        self.assertEqual(items[2]['number'], 2)

    def test_unsafe_link_is_neutralised(self):
        markup = rich_to_paragraphs('<p><a href="javascript:alert(1)">x</a></p>')[0]['markup']
        self.assertNotIn('javascript', markup)


class LetterDesignTests(TestCase):
    def test_unknown_block_is_refused(self):
        with self.assertRaises(LetterError):
            normalise_data({'blocks': [{'type': 'script', 'props': {}}]})

    def test_numbers_are_clamped(self):
        data = normalise_data({'blocks': [{'type': 'spacer', 'props': {'height_mm': 9999}}]})
        self.assertEqual(data['blocks'][0]['props']['height_mm'], 80)

    def test_pdf_is_drawn_for_every_block_kind(self):
        data = normalise_data({'blocks': [
            {'type': 'meta', 'props': {'left': 'Ref {reference}'}}, {'type': 'heading', 'props': {'text': 'T'}},
            {'type': 'paragraph', 'props': {'html': '<p>{employee_name}</p>'}}, {'type': 'section', 'props': {'title': 'S', 'html': '<p>x</p>'}},
            {'type': 'details', 'props': {'rows': [{'label': 'a', 'value': 'b'}]}}, {'type': 'table', 'props': {'columns': 2, 'rows': [['1', '2']]}},
            {'type': 'salary_table', 'props': {}}, {'type': 'signature', 'props': {'lines': ['a', 'b']}}, {'type': 'acceptance', 'props': {}},
            {'type': 'divider', 'props': {}}, {'type': 'spacer', 'props': {}}, {'type': 'page_break', 'props': {}},
        ]})
        self.assertTrue(render_letter_pdf(data, None, sample_context()).startswith(b'%PDF'))


class LetterServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='hr@example.com', password='x-Pass-12345', full_name='HR User')
        self.design = LetterPageDesign.objects.create(name='Test', footer_columns=[{'title': 'T', 'lines': ['l']}])

    def test_save_keeps_versions(self):
        template = LetterTemplate.objects.create(code='t', name='T', data={'blocks': []})
        save_template(template, {'blocks': []}, self.user)
        save_template(template, {'blocks': [{'type': 'spacer', 'props': {}}]}, self.user)
        self.assertEqual(template.versions.count(), 2)
        self.assertEqual(template.version, 2)

    def test_employee_context_uses_the_record(self):
        context = employee_context(self.user)
        self.assertEqual(context['employee_name'], 'HR User')

    def test_draw_pdf_with_page_design(self):
        template = LetterTemplate.objects.create(code='u', name='U', data={'blocks': [{'id': 'a', 'type': 'spacer', 'props': {'height_mm': 8}}]},
                                                 page_design=self.design)
        self.assertTrue(draw_pdf(template, sample_context()).startswith(b'%PDF'))


class LetterApiTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='admin@example.com', password='x-Pass-12345', full_name='Admin')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def test_create_edit_preview_and_restore(self):
        created = self.client.post('/api/settings/letters/templates/', {'name': 'Experience letter', 'letter_type': 'experience'}, format='json')
        self.assertEqual(created.status_code, 201)
        pk = created.json()['data']['id']
        data = created.json()['data']['data']
        data['blocks'].append({'id': 'x', 'type': 'spacer', 'props': {'height_mm': 5}})
        saved = self.client.put(f'/api/settings/letters/templates/{pk}/', {'data': data}, format='json')
        self.assertEqual(saved.json()['data']['version'], 2)
        preview = self.client.post('/api/settings/letters/preview/', {'template_id': pk, 'data': data}, format='json')
        self.assertEqual(preview['Content-Type'], 'application/pdf')
        restored = self.client.post(f'/api/settings/letters/templates/{pk}/versions/1/restore/')
        self.assertEqual(restored.json()['data']['version'], 3)

    def test_archive_not_delete(self):
        pk = self.client.post('/api/settings/letters/templates/', {'name': 'X'}, format='json').json()['data']['id']
        self.client.delete(f'/api/settings/letters/templates/{pk}/')
        self.assertFalse(LetterTemplate.objects.get(pk=pk).is_active)

    def test_bad_design_is_refused(self):
        pk = self.client.post('/api/settings/letters/templates/', {'name': 'Y'}, format='json').json()['data']['id']
        bad = self.client.put(f'/api/settings/letters/templates/{pk}/', {'data': {'blocks': [{'type': 'nope'}]}}, format='json')
        self.assertEqual(bad.status_code, 400)

    def test_employee_cannot_manage_letters(self):
        employee = User.objects.create_user(email='emp@example.com', password='x-Pass-12345', full_name='Emp')
        client = APIClient()
        client.force_authenticate(employee)
        self.assertEqual(client.get('/api/settings/letters/templates/').status_code, 403)

    def test_page_design_rejects_bad_colour_and_name(self):
        created = self.client.post('/api/settings/letters/page-designs/', {'name': 'A', 'footer_bg': 'red'}, format='json')
        self.assertEqual(created.json()['data']['footer_bg'], '#0b2a5b')
        dupe = self.client.post('/api/settings/letters/page-designs/', {'name': 'A'}, format='json')
        self.assertEqual(dupe.status_code, 400)


class StarterLetterTests(TestCase):
    def test_every_starter_letter_draws(self):
        starters = LetterTemplate.objects.all()
        self.assertGreaterEqual(starters.count(), 7)
        for template in starters:
            self.assertTrue(draw_pdf(template, sample_context()).startswith(b'%PDF'), template.code)
