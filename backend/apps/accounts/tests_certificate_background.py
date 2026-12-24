"""A certificate's own artwork (a picture or the first page of a PDF) fills the page; the wording is printed inside it."""
from io import BytesIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.letter_blocks import normalise_data
from apps.accounts.letter_certificate import DEFAULT_NAME_AREA, MAX_COVERS, clean_covers, clean_style
from apps.accounts.letter_pdf import render_letter_pdf
from apps.accounts.letter_seed_data import CERTIFICATE_INTERNSHIP
from apps.accounts.models import LetterPageDesign
from apps.accounts.tests_certificates import CONTEXT

URL = '/api/settings/letters/page-designs/{}/image/'


def _picture(size=(1400, 990), colour=(20, 80, 160), fmt='PNG') -> bytes:
    buffer = BytesIO()
    Image.new('RGB', size, colour).save(buffer, format=fmt)
    return buffer.getvalue()


def _pdf(landscape_page=True) -> bytes:
    buffer = BytesIO()
    page = landscape(A4) if landscape_page else A4
    pdf = canvas.Canvas(buffer, pagesize=page)
    pdf.setFillColorRGB(0.8, 0.6, 0.1)
    pdf.rect(20, 20, page[0] - 40, page[1] - 40, stroke=1, fill=0)
    pdf.save()
    return buffer.getvalue()


class BackgroundTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(make_user('cert.bg@example.com', is_superuser=True, full_name='Admin'))
        self.design = LetterPageDesign.objects.create(name='Cert BG', layout='certificate')

    def upload(self, content, name, mime):
        return self.client.post(URL.format(self.design.pk), {'slot': 'background', 'file': SimpleUploadedFile(name, content, content_type=mime)}, format='multipart')

    def test_a_landscape_picture_becomes_the_page_background(self):
        response = self.upload(_picture(), 'art.png', 'image/png')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['data']['background_url'])

    def test_a_pdf_is_drawn_and_stored_as_a_picture(self):
        response = self.upload(_pdf(), 'art.pdf', 'application/pdf')
        self.assertEqual(response.status_code, 200, response.content)
        self.design.refresh_from_db()
        self.assertTrue(self.design.background_image.name.endswith('.png'))

    def test_a_portrait_file_is_refused(self):
        self.assertEqual(self.upload(_picture((990, 1400)), 'p.png', 'image/png').status_code, 400)
        self.assertEqual(self.upload(_pdf(False), 'p.pdf', 'application/pdf').status_code, 400)

    def test_a_pdf_is_not_accepted_for_the_banner_slot(self):
        response = self.client.post(URL.format(self.design.pk), {'slot': 'banner', 'file': SimpleUploadedFile('a.pdf', _pdf(), content_type='application/pdf')}, format='multipart')
        self.assertEqual(response.status_code, 400)

    def test_the_certificate_draws_over_the_artwork_on_one_landscape_page(self):
        # Storage is offline under test, so the stored file cannot be read back: hand the renderer the picture directly.
        artwork = ImageReader(BytesIO(_picture()))
        with mock.patch('apps.accounts.letter_pdf.read_image', side_effect=lambda field: artwork if field is self.design.background_image else None):
            self.design.background_image = 'letters/art.png'
            pdf = render_letter_pdf(normalise_data(CERTIFICATE_INTERNSHIP), self.design, CONTEXT, 'Certificate')
        reader = PdfReader(BytesIO(pdf))
        self.assertEqual(len(reader.pages), 1)
        self.assertIn('Test Person', reader.pages[0].extract_text())
        self.assertEqual(len(reader.pages[0].images), 1)   # the artwork fills the page; no drawn frame competes with it

    def test_the_wording_insets_are_kept_within_limits(self):
        self.assertEqual(clean_style({'inset_top_mm': 500, 'inset_side_mm': -4, 'inset_bottom_mm': 'x'}), {**clean_style({}), 'inset_top_mm': 90, 'inset_side_mm': 10})


class CertificateFromFileTests(TestCase):
    URL = '/api/settings/letters/page-designs/certificate-from-file/'

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(make_user('cert.file@example.com', is_superuser=True, full_name='Admin'))

    def post(self, content, name, mime, title='From file'):
        return self.client.post(self.URL, {'name': title, 'file': SimpleUploadedFile(name, content, content_type=mime)}, format='multipart')

    def test_a_pdf_makes_a_certificate_design_with_the_artwork_and_its_colour(self):
        response = self.post(_pdf(), 'cert.pdf', 'application/pdf')
        self.assertEqual(response.status_code, 201, response.content)
        design = LetterPageDesign.objects.get(name='From file')
        self.assertEqual(design.layout, 'certificate')
        self.assertTrue(design.background_image)

    def test_a_picture_works_and_sets_the_accent_from_its_main_colour(self):
        response = self.post(_picture(), 'cert.png', 'image/png', 'From picture')
        self.assertEqual(response.status_code, 201, response.content)
        accent = LetterPageDesign.objects.get(name='From picture').accent_color   # near the picture's blue (colour reduction is approximate)
        self.assertRegex(accent, r'^#1[0-9a-f]{1}[4-6][0-9a-f]{1}[89a][0-9a-f]$')

    def test_new_artwork_starts_with_a_name_position_so_no_wording_prints_over_it(self):
        self.post(_picture(), 'cert.png', 'image/png', 'Default name')
        style = LetterPageDesign.objects.get(name='Default name').style
        self.assertEqual(clean_style(style)['name_area'], clean_style({'name_area': DEFAULT_NAME_AREA})['name_area'])
        self.assertIsNotNone(clean_style(style)['name_area'])

    def test_it_shows_in_the_certificate_list_not_the_letter_list(self):
        self.post(_picture(), 'cert.png', 'image/png', 'Listed')
        certificates = [item['name'] for item in self.client.get('/api/settings/letters/page-designs/?layout=certificate').json()['data']]
        letters = [item['name'] for item in self.client.get('/api/settings/letters/page-designs/').json()['data']]
        self.assertIn('Listed', certificates)
        self.assertNotIn('Listed', letters)

    def test_portrait_wrong_type_and_missing_file_are_refused_and_nothing_is_created(self):
        before = LetterPageDesign.objects.count()
        self.assertEqual(self.post(_picture((990, 1400)), 'p.png', 'image/png').status_code, 400)
        self.assertEqual(self.post(b'hello', 'a.txt', 'text/plain').status_code, 400)
        self.assertEqual(self.client.post(self.URL, {'name': 'x'}, format='multipart').status_code, 400)
        self.assertEqual(LetterPageDesign.objects.count(), before)


class CoverAreaTests(TestCase):
    def test_boxes_are_kept_within_the_page_and_bad_ones_dropped(self):
        covers = clean_covers([
            {'x': 0.1, 'y': 0.2, 'w': 0.5, 'h': 0.1, 'colour': '#FFFFFF'},
            {'x': 0.9, 'y': 0.9, 'w': 0.5, 'h': 0.5, 'colour': 'red'},   # runs off the page: trimmed; bad colour -> copy the artwork's
            {'x': 0.1, 'y': 0.1, 'w': 0.001, 'h': 0.5},                  # too thin: dropped
            {'x': 'a', 'y': 0, 'w': 1, 'h': 1}, 'junk', None,
        ])
        self.assertEqual(len(covers), 2)
        self.assertAlmostEqual(covers[1]['w'], 0.1)
        self.assertEqual(covers[1]['colour'], '')

    def test_at_most_the_limit_of_boxes_is_kept(self):
        many = [{'x': 0, 'y': 0, 'w': 0.1, 'h': 0.1}] * 100
        self.assertEqual(len(clean_covers(many)), MAX_COVERS)

    def test_a_cover_hides_the_artwork_text_with_the_surrounding_colour_on_the_page(self):
        image = Image.new('RGB', (1000, 700), (250, 240, 200))
        artwork = ImageReader(BytesIO(self._png(image)))
        from apps.accounts.letter_certificate import _surrounding_colour
        self.assertEqual(_surrounding_colour(artwork, {'x': 0.3, 'y': 0.3, 'w': 0.2, 'h': 0.1}), '#faf0c8')

    def test_covers_survive_the_style_round_trip_and_render(self):
        design = LetterPageDesign.objects.create(name='Cover', layout='certificate', style={'covers': [{'x': 0.2, 'y': 0.2, 'w': 0.5, 'h': 0.1, 'colour': '#ffffff'}]})
        self.assertEqual(len(clean_style(design.style)['covers']), 1)
        artwork = ImageReader(BytesIO(self._png(Image.new('RGB', (1400, 990), (20, 80, 160)))))
        design.background_image = 'letters/x.png'
        with mock.patch('apps.accounts.letter_pdf.read_image', side_effect=lambda field: artwork if field is design.background_image else None):
            pdf = render_letter_pdf(normalise_data(CERTIFICATE_INTERNSHIP), design, CONTEXT, 'Certificate')
        self.assertEqual(len(PdfReader(BytesIO(pdf)).pages), 1)

    @staticmethod
    def _png(image) -> bytes:
        buffer = BytesIO()
        image.save(buffer, format='PNG')
        return buffer.getvalue()


class ReadableAccentTests(TestCase):
    def test_a_pale_colour_is_skipped_and_a_dark_one_chosen(self):
        from apps.accounts.views.letter_pdf_import import _readable_accent
        self.assertEqual(_readable_accent(['#dfd6cc', '#d81b60', '#1f4fa8']), '#d81b60')
        self.assertEqual(_readable_accent(['#dfd6cc', '#f0e0c0']), '')


class SmallArtworkTests(TestCase):
    def test_a_small_picture_is_refused_with_a_plain_reason(self):
        client = APIClient()
        client.force_authenticate(make_user('cert.small@example.com', is_superuser=True, full_name='Admin'))
        design = LetterPageDesign.objects.create(name='Small', layout='certificate')
        response = client.post(URL.format(design.pk), {'slot': 'background', 'file': SimpleUploadedFile('s.png', _picture((652, 468)), content_type='image/png')}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('652 pixels wide', response.json()['message'])


class CoverSaveRoundTripTests(TestCase):
    def test_covers_sent_with_the_design_are_saved_and_returned(self):
        client = APIClient()
        client.force_authenticate(make_user('cert.cover.api@example.com', is_superuser=True, full_name='Admin'))
        design = LetterPageDesign.objects.create(name='Cover API', layout='certificate')
        body = {'name': 'Cover API', 'style': {**clean_style({}), 'covers': [{'x': 0.2, 'y': 0.1, 'w': 0.5, 'h': 0.2, 'colour': ''}]}}
        response = client.put(f'/api/settings/letters/page-designs/{design.pk}/', body, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()['data']['style']['covers']), 1)
        design.refresh_from_db()
        self.assertEqual(len(design.style['covers']), 1)
        again = client.get(f'/api/settings/letters/page-designs/{design.pk}/').json()['data']
        self.assertEqual(again['style']['covers'][0]['w'], 0.5)


class NameOnlyTests(TestCase):
    def _render(self, name_area, name='Asha Verma'):
        design = LetterPageDesign.objects.create(name=f'Name only {LetterPageDesign.objects.count()}', layout='certificate', accent_color='#d81b60',
                                                 style={'name_area': name_area} if name_area else {})
        artwork = ImageReader(BytesIO(CoverAreaTests._png(Image.new('RGB', (1400, 990), (255, 255, 255)))))
        design.background_image = 'letters/x.png'
        context = {**CONTEXT, 'employee_name': name}
        with mock.patch('apps.accounts.letter_pdf.read_image', side_effect=lambda field: artwork if field is design.background_image else None):
            return PdfReader(BytesIO(render_letter_pdf(normalise_data(CERTIFICATE_INTERNSHIP), design, context, 'Certificate')))

    def test_only_the_employee_name_is_printed_on_the_artwork(self):
        reader = self._render({'x': 0.25, 'y': 0.45, 'w': 0.5, 'h': 0.1, 'colour': ''})
        text = reader.pages[0].extract_text()
        self.assertEqual(len(reader.pages), 1)
        self.assertIn('Asha Verma', text)
        self.assertNotIn('CERTIFICATE', text)   # none of the template's own wording is drawn

    def test_without_a_name_area_the_template_wording_is_printed_as_before(self):
        text = self._render(None).pages[0].extract_text()
        self.assertIn('Asha Verma', text)
        self.assertIn('CERTIFICATE', text.upper())

    def test_a_long_name_is_shrunk_to_fit_and_a_bad_area_is_dropped(self):
        self.assertIn('A Very Long Name Indeed For The Box', self._render({'x': 0.4, 'y': 0.45, 'w': 0.2, 'h': 0.1, 'colour': ''}, 'A Very Long Name Indeed For The Box').pages[0].extract_text())
        self.assertIsNone(clean_style({'name_area': {'x': 0.1, 'y': 0.1, 'w': 0.0, 'h': 0.1}})['name_area'])


class NoDesignAtAllTests(TestCase):
    def test_a_certificate_is_still_drawn_landscape_when_every_design_was_deleted(self):
        from apps.accounts.models import LetterTemplate
        from apps.accounts.services_letter import draw_pdf, sample_context
        LetterPageDesign.objects.filter(layout='certificate').delete()
        template = LetterTemplate.objects.filter(letter_type='certificate', is_active=True).first()
        reader = PdfReader(BytesIO(draw_pdf(template, sample_context())))
        box = reader.pages[0].mediabox
        self.assertGreater(float(box.width), float(box.height))
        self.assertEqual(len(reader.pages), 1)
