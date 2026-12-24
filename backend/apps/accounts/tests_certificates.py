"""Certificates: a landscape page of their own, designs and lists kept apart from the PDF letters, and the style choices checked."""
from io import BytesIO
from types import SimpleNamespace

from django.test import TestCase
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.accounts.letter_blocks import normalise_data
from apps.accounts.letter_certificate import FRAME_COLOURS, clean_style
from apps.accounts.letter_pdf import render_letter_pdf
from apps.accounts.letter_seed_data import CERTIFICATE_INTERNSHIP
from apps.accounts.models import LetterPageDesign, LetterTemplate, User
from apps.accounts.services_letter import effective_design

CONTEXT = {'employee_name': 'Test Person', 'company_name': 'Test Company', 'designation': 'Intern', 'internship_start': '1 July 2026', 'last_working_date': '1 December 2026'}


def _design(**over):
    values = dict(layout='certificate', accent_color='#d81b60', style={}, margin_side_mm=34, font_size=12, banner_image=None, footer_columns=[{'title': 'Integrity', 'lines': []}])
    values.update(over)
    return SimpleNamespace(**values)


class CertificatePageTests(TestCase):
    def test_a_certificate_is_one_landscape_page(self):
        pdf = render_letter_pdf(normalise_data(CERTIFICATE_INTERNSHIP), _design(), CONTEXT, 'Certificate')
        reader = PdfReader(BytesIO(pdf))
        self.assertEqual(len(reader.pages), 1)
        box = reader.pages[0].mediabox
        self.assertGreater(float(box.width), float(box.height))
        self.assertIn('Test Person', reader.pages[0].extract_text())

    def test_every_frame_colour_and_font_choice_draws(self):
        for key in FRAME_COLOURS:
            style = {'frame': key, 'title_font': 'cinzel', 'script_font': 'parisienne', 'values_font': 'montserrat', 'show_seal': False}
            pdf = render_letter_pdf(normalise_data(CERTIFICATE_INTERNSHIP), _design(style=style), CONTEXT, 'Certificate')
            self.assertTrue(pdf.startswith(b'%PDF'))

    def test_unknown_style_values_fall_back_to_the_defaults(self):
        style = clean_style({'frame': 'neon', 'title_font': '../../etc/passwd', 'show_seal': 0, 'extra': 'x'})
        self.assertEqual((style['frame'], style['title_font'], style['show_seal']), ('gold', 'playfair', False))
        self.assertNotIn('extra', style)

    def test_an_ordinary_letter_heading_style_is_kept_plain(self):
        data = normalise_data({'blocks': [{'type': 'heading', 'props': {'text': 'Hi', 'style': 'wild'}}]})
        self.assertEqual(data['blocks'][0]['props']['style'], 'plain')


class CertificateSeparationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='cert-admin@example.com', password='x-Pass-12345', full_name='Admin')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def test_the_starter_certificate_is_seeded_with_its_own_design(self):
        template = LetterTemplate.objects.get(code='internship-certificate')
        self.assertEqual(template.letter_type, 'certificate')
        self.assertEqual(template.page_design.layout, 'certificate')

    def test_page_design_lists_are_kept_apart(self):
        letters = self.client.get('/api/settings/letters/page-designs/').json()['data']
        certificates = self.client.get('/api/settings/letters/page-designs/?layout=certificate').json()['data']
        self.assertTrue(letters and all(item['layout'] == 'letter' for item in letters))
        self.assertTrue(certificates and all(item['layout'] == 'certificate' for item in certificates))

    def test_a_new_certificate_design_can_be_created_and_styled_but_never_changes_kind(self):
        created = self.client.post('/api/settings/letters/page-designs/', {'layout': 'certificate', 'accent_color': '#1f4fa8', 'style': {'frame': 'royal'}}, format='json')
        self.assertEqual(created.status_code, 201)
        design = created.json()['data']
        self.assertEqual((design['layout'], design['accent_color'], design['style']['frame']), ('certificate', '#1f4fa8', 'royal'))
        again = self.client.put(f"/api/settings/letters/page-designs/{design['id']}/", {'layout': 'letter'}, format='json').json()['data']
        self.assertEqual(again['layout'], 'certificate')

    def test_making_a_certificate_design_the_default_leaves_the_letter_default_alone(self):
        letter_default = LetterPageDesign.objects.get(layout='letter', is_default=True)
        extra = LetterPageDesign.objects.create(name='Second certificate', layout='certificate')
        self.client.put(f'/api/settings/letters/page-designs/{extra.pk}/', {'is_default': True}, format='json')
        letter_default.refresh_from_db()
        self.assertTrue(letter_default.is_default)
        self.assertEqual(LetterPageDesign.objects.filter(layout='certificate', is_default=True).count(), 1)

    def test_the_letters_list_never_shows_certificates_and_the_other_way_round(self):
        letters = self.client.get('/api/settings/letters/templates/').json()['data']['results']
        certificates = self.client.get('/api/settings/letters/templates/?kind=certificate').json()['data']['results']
        self.assertNotIn('certificate', {item['letter_type'] for item in letters})
        self.assertEqual({item['letter_type'] for item in certificates}, {'certificate'})

    def test_a_certificate_is_never_drawn_on_a_letter_design_by_default(self):
        template = LetterTemplate.objects.get(code='internship-certificate')
        template.page_design = None
        self.assertEqual(effective_design(template).layout, 'certificate')
        letter = LetterTemplate.objects.exclude(letter_type='certificate').first()
        letter.page_design = None
        self.assertEqual(effective_design(letter).layout, 'letter')
