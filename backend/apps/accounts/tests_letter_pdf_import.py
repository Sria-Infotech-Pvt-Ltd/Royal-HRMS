"""Creating a page design from a PDF you like: the first page is drawn, then the banner and footer are cut out."""
import json
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.letter_pdf_import import PdfImportError, cut_areas, preview_first_page
from apps.accounts.models import LetterPageDesign


def _sample_pdf() -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFillColorRGB(0.1, 0.3, 0.7)
    pdf.rect(0, A4[1] - 80, A4[0], 80, stroke=0, fill=1)      # a blue banner across the top
    pdf.setFillColorRGB(0.05, 0.15, 0.35)
    pdf.rect(0, 0, A4[0], 60, stroke=0, fill=1)               # a dark footer band
    pdf.drawString(100, 500, 'Body text')
    pdf.save()
    return buffer.getvalue()


class PdfImportEngineTests(TestCase):
    def test_first_page_is_drawn_with_the_brand_colours_found(self):
        result = preview_first_page(_sample_pdf())
        self.assertTrue(result['png'].startswith(b'\x89PNG'))
        self.assertEqual(result['page_count'], 1)
        self.assertTrue(result['colours'])

    def test_an_area_is_cut_and_its_printed_height_worked_out(self):
        cuts = cut_areas(_sample_pdf(), {'banner': {'x': 0, 'y': 0, 'w': 1, 'h': 0.1}})
        self.assertTrue(cuts['banner']['png'].startswith(b'\x89PNG'))
        self.assertAlmostEqual(cuts['banner']['height_mm'], 29.7, delta=2)

    def test_junk_and_bad_areas_are_refused(self):
        with self.assertRaises(PdfImportError):
            preview_first_page(b'not a pdf')
        with self.assertRaises(PdfImportError):
            cut_areas(_sample_pdf(), {'banner': {'x': 0.9, 'y': 0, 'w': 0.5, 'h': 0.1}})


class PdfImportApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(make_user('pdfimport@example.com', is_superuser=True, full_name='Admin'))

    def _file(self, content=None, name='design.pdf', mime='application/pdf'):
        return SimpleUploadedFile(name, content if content is not None else _sample_pdf(), content_type=mime)

    def test_preview_returns_a_picture(self):
        response = self.client.post('/api/settings/letters/pdf-import/preview/', {'file': self._file()}, format='multipart')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['data']['image'].startswith('data:image/png;base64,'))

    def test_create_makes_a_design_with_both_images(self):
        response = self.client.post('/api/settings/letters/page-designs/from-pdf/', {
            'file': self._file(), 'name': 'From my PDF',
            'banner': json.dumps({'x': 0, 'y': 0, 'w': 1, 'h': 0.1}), 'footer': json.dumps({'x': 0, 'y': 0.93, 'w': 1, 'h': 0.07}),
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        design = LetterPageDesign.objects.get(name='From my PDF')
        self.assertTrue(design.banner_image and design.footer_image)
        self.assertTrue(response.data['data']['banner_url'])

    def test_nothing_marked_or_wrong_file_type_is_refused(self):
        none_marked = self.client.post('/api/settings/letters/page-designs/from-pdf/', {'file': self._file(), 'name': 'x'}, format='multipart')
        self.assertEqual(none_marked.status_code, 400)
        wrong = self.client.post('/api/settings/letters/pdf-import/preview/', {'file': self._file(b'hello', 'a.txt', 'text/plain')}, format='multipart')
        self.assertEqual(wrong.status_code, 400)

    def test_employees_cannot_use_it(self):
        client = APIClient()
        client.force_authenticate(make_user('plain.pdfimport@example.com', full_name='Plain'))
        self.assertEqual(client.post('/api/settings/letters/pdf-import/preview/', {'file': self._file()}, format='multipart').status_code, 403)


class UseForAllLettersTests(TestCase):
    def test_the_design_becomes_default_and_every_letter_moves_onto_it(self):
        from apps.accounts.models import LetterTemplate
        old, new = LetterPageDesign.objects.create(name='Old', is_default=True), LetterPageDesign.objects.create(name='New')
        LetterTemplate.objects.create(code='t1', name='T1', page_design=old)
        LetterTemplate.objects.create(code='t2', name='T2', page_design=None)
        expected = LetterTemplate.objects.exclude(page_design=new).exclude(letter_type='certificate').count()   # the seeded letters too; certificates keep their own designs
        client = APIClient()
        client.force_authenticate(make_user('useall@example.com', is_superuser=True, full_name='Admin'))
        response = client.post(f'/api/settings/letters/page-designs/{new.pk}/use-for-all/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data']['moved'], expected)
        self.assertGreaterEqual(expected, 2)
        self.assertEqual(list(LetterPageDesign.objects.filter(layout='letter', is_default=True).values_list('name', flat=True)), ['New'])
        self.assertFalse(LetterTemplate.objects.exclude(page_design=new).exclude(letter_type='certificate').exists())
