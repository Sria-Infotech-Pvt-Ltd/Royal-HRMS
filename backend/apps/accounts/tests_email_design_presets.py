"""Saved email designs: made from an image, PDF or Word file, and made the default."""
import json
import zipfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from rest_framework.test import APIClient

from apps.accounts.email_design_import import DesignImportError, detect_kind, pieces, preview
from apps.accounts.email_layouts import DesignTheme, premium_email_wrapper
from apps.accounts.factories import make_user
from apps.accounts.models import EmailDesign, EmailDesignPreset


def _png(colour=(20, 80, 200), size=(600, 300)) -> bytes:
    buffer = BytesIO()
    Image.new('RGB', size, colour).save(buffer, format='PNG')
    return buffer.getvalue()


def _pdf() -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFillColorRGB(0.1, 0.3, 0.7)
    pdf.rect(0, A4[1] - 80, A4[0], 80, stroke=0, fill=1)
    pdf.save()
    return buffer.getvalue()


def _docx(with_picture=True) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('word/document.xml', '<w><a:srgbClr val="1F4E99"/><a:srgbClr val="1F4E99"/><a:srgbClr val="FFFFFF"/></w>')
        if with_picture:
            archive.writestr('word/media/image1.png', _png())
            archive.writestr('word/media/image2.png', _png((200, 30, 30), (600, 100)))
    return buffer.getvalue()


class ImportEngineTests(SimpleTestCase):
    def test_the_kind_comes_from_the_file_itself(self):
        self.assertEqual(detect_kind(_png()), 'image')
        self.assertEqual(detect_kind(_pdf()), 'pdf')
        self.assertEqual(detect_kind(_docx()), 'docx')
        with self.assertRaises(DesignImportError):
            detect_kind(b'MZ not a document')

    def test_an_image_and_a_pdf_show_a_page_and_colours(self):
        for data in (_png(), _pdf()):
            result = preview(data)
            self.assertTrue(result['png'].startswith(b'\x89PNG'))
            self.assertTrue(result['colours'])

    def test_a_word_file_offers_its_pictures_and_colours_without_grey_or_white(self):
        result = preview(_docx())
        self.assertEqual(len(result['pictures']), 2)
        self.assertEqual(result['colours'], ['#1f4e99'])

    def test_a_word_file_without_pictures_is_refused_with_a_reason(self):
        with self.assertRaises(DesignImportError):
            preview(_docx(with_picture=False))

    def test_pieces_are_cut_from_a_page_or_picked_from_a_word_file(self):
        cuts = pieces(_png(), boxes={'banner': {'x': 0, 'y': 0, 'w': 1, 'h': 0.2}})
        self.assertTrue(cuts['banner'].startswith(b'\x89PNG'))
        picked = pieces(_docx(), picture_indexes={'banner': 0, 'footer': 1})
        self.assertEqual(set(picked), {'banner', 'footer'})
        with self.assertRaises(DesignImportError):
            pieces(_docx(), picture_indexes={'banner': 9})
        with self.assertRaises(DesignImportError):
            pieces(_png(), boxes={'banner': {'x': 0.9, 'y': 0, 'w': 0.5, 'h': 0.1}})


class MailShapeTests(SimpleTestCase):
    def test_a_banner_and_footer_picture_replace_the_header_and_footer(self):
        theme = DesignTheme(banner_url='https://cdn.example.com/b.png', footer_url='https://cdn.example.com/f.png')
        html = premium_email_wrapper('<p>Hi</p>', 'Acme', 'https://cdn.example.com/logo.png', 'acme.example', 'Road 1', theme=theme)
        self.assertIn('https://cdn.example.com/b.png', html)
        self.assertIn('https://cdn.example.com/f.png', html)
        self.assertNotIn('logo.png', html)


class PresetApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(make_user('emaildesign@example.com', is_superuser=True, full_name='Admin'))

    def _file(self, data, name='design.png', mime='image/png'):
        return SimpleUploadedFile(name, data, content_type=mime)

    def _create(self, name='Brand', **extra):
        body = {'file': self._file(_png()), 'name': name, 'accent': '#1f4e99',
                'banner': json.dumps({'x': 0, 'y': 0, 'w': 1, 'h': 0.2}), 'footer': json.dumps({'x': 0, 'y': 0.85, 'w': 1, 'h': 0.15}), **extra}
        return self.client.post('/api/settings/email-designs/import/', body, format='multipart')

    def test_preview_then_create_makes_a_design_with_both_pictures(self):
        shown = self.client.post('/api/settings/email-designs/import/preview/', {'file': self._file(_png())}, format='multipart')
        self.assertEqual(shown.status_code, 200, shown.data)
        self.assertTrue(shown.data['data']['image'].startswith('data:image/png;base64,'))
        created = self._create()
        self.assertEqual(created.status_code, 201, created.data)
        preset = EmailDesignPreset.objects.get(name='Brand')
        self.assertTrue(preset.banner_image and preset.footer_image)
        self.assertFalse(preset.is_default)

    def test_a_word_file_can_be_used_by_picking_its_pictures(self):
        response = self.client.post('/api/settings/email-designs/import/', {
            'file': self._file(_docx(), 'brand.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
            'name': 'From Word', 'banner_picture': '1'}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)

    def test_nothing_chosen_a_duplicate_name_or_a_wrong_file_is_refused(self):
        none = self.client.post('/api/settings/email-designs/import/', {'file': self._file(_png()), 'name': 'x'}, format='multipart')
        self.assertEqual(none.status_code, 400)
        self.assertEqual(self._create().status_code, 201)
        self.assertEqual(self._create().status_code, 400)
        wrong = self.client.post('/api/settings/email-designs/import/preview/', {'file': self._file(b'hello', 'a.txt', 'text/plain')}, format='multipart')
        self.assertEqual(wrong.status_code, 400)

    def test_making_one_the_default_puts_it_on_the_live_design_and_in_the_mail(self):
        first, second = self._create('One').data['data'], self._create('Two').data['data']
        self.assertEqual(self.client.post(f"/api/settings/email-designs/{first['id']}/make-default/").status_code, 200)
        self.assertEqual(self.client.post(f"/api/settings/email-designs/{second['id']}/make-default/").status_code, 200)
        self.assertEqual(list(EmailDesignPreset.objects.filter(is_default=True).values_list('name', flat=True)), ['Two'])
        live = EmailDesign.objects.get()
        self.assertEqual(live.accent_color, '#1f4e99')
        self.assertTrue(live.banner_image and live.footer_image)
        self.assertEqual(self.client.get('/api/settings/email-design/').data['data']['banner_url'], live.banner_image.url)

    def test_the_default_cannot_be_deleted_and_reset_clears_it(self):
        made = self._create('One').data['data']
        self.client.post(f"/api/settings/email-designs/{made['id']}/make-default/")
        self.assertEqual(self.client.delete(f"/api/settings/email-designs/{made['id']}/").status_code, 409)
        self.client.delete('/api/settings/email-design/')
        self.assertFalse(EmailDesignPreset.objects.filter(is_default=True).exists())
        self.assertEqual(self.client.delete(f"/api/settings/email-designs/{made['id']}/").status_code, 200)

    def test_a_picture_can_be_taken_off_the_live_design(self):
        made = self._create('One').data['data']
        self.client.post(f"/api/settings/email-designs/{made['id']}/make-default/")
        response = self.client.delete('/api/settings/email-design/image/?slot=banner')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data['data']['banner_url'])
        self.assertIsNotNone(response.data['data']['footer_url'])
