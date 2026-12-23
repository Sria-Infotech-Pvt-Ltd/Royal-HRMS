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
from apps.accounts.letter_certificate import clean_style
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
