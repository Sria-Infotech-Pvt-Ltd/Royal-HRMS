"""The company's logo on the payslip and Form 16 PDFs: drawn when there is a readable one, and a PDF is still produced when there is not."""
import datetime
import io
from types import SimpleNamespace
from unittest import mock

import requests
from django.core.cache import cache
from django.db.models.fields.files import FieldFile
from django.test import SimpleTestCase
from PIL import Image
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import Frame

from apps.payroll import services_form16_pdf, services_payslip_pdf, services_payslip_pdf_layout
from apps.accounts.models import Company
from apps.payroll.services_pdf_branding import (
    BADGE_HEIGHT, LOGO_UNREACHABLE_KEY, MAX_LOGO_BYTES, TITLE_MIN_SIZE, TITLE_SIZE, _fetched_logo, draw_company_logo, draw_company_title,
    read_company_logo, read_payslip_logo,
)


def _png(width=120, height=60, colour=(200, 40, 40, 255)) -> bytes:
    buffer = io.BytesIO()
    Image.new('RGBA', (width, height), colour).save(buffer, format='PNG')
    return buffer.getvalue()


def _company(data: bytes | None, **extra):
    logo = SimpleNamespace(open=lambda mode='rb': io.BytesIO(data), __bool__=lambda self: True) if data is not None else None
    # SimpleNamespace has no truthiness hook: a tiny class gives the same shape as a Django FieldFile (truthy when a file is set).
    class _Logo:
        def open(self, mode='rb'):
            return io.BytesIO(data)

        def __bool__(self):
            return True

    return SimpleNamespace(company_name='Sria Infotech Pvt Ltd', city='Hyderabad', state='Telangana', pan='', tan='', logo=_Logo() if logo else None, **extra)


def _canvas():
    buffer = io.BytesIO()
    return pdfcanvas.Canvas(buffer, pagesize=services_payslip_pdf.A4), buffer


class DrawCompanyLogoTests(SimpleTestCase):
    def test_draws_a_readable_logo_and_says_how_far_to_move_the_name(self):
        c, buffer = _canvas()
        used = draw_company_logo(c, _company(_png()), 40, 800)
        c.showPage(); c.save()
        self.assertGreater(used, 0)
        # A 2:1 logo is fitted into the badge, so the badge is as wide as the logo is tall x 2 (plus its margin), not the full maximum.
        self.assertLess(used, 40 * 3.0 + BADGE_HEIGHT * 3)
        self.assertGreater(len(buffer.getvalue()), 1000)

    def test_no_logo_draws_nothing_and_uses_no_space(self):
        c, _ = _canvas()
        self.assertEqual(draw_company_logo(c, SimpleNamespace(logo=None), 40, 800), 0.0)
        self.assertEqual(draw_company_logo(c, None, 40, 800), 0.0)

    def test_an_unreadable_or_unsupported_file_is_left_out_without_failing(self):
        c, _ = _canvas()
        for data in (b'not an image at all', b'<svg xmlns="http://www.w3.org/2000/svg"></svg>', b''):
            self.assertEqual(draw_company_logo(c, _company(data), 40, 800), 0.0, data[:20])

    def test_a_file_that_cannot_be_opened_is_left_out_without_failing(self):
        class _Missing:
            def open(self, mode='rb'):
                raise FileNotFoundError('gone from storage')

            def __bool__(self):
                return True

        c, _ = _canvas()
        self.assertEqual(draw_company_logo(c, SimpleNamespace(logo=_Missing()), 40, 800), 0.0)

    def test_a_very_tall_and_a_very_wide_logo_both_fit_the_badge(self):
        for width, height in ((30, 400), (900, 30)):
            c, _ = _canvas()
            used = draw_company_logo(c, _company(_png(width, height)), 40, 800)
            self.assertGreater(used, 0)
            self.assertLessEqual(used, 34 * 2.8346 + 4 * 2.8346 + 0.5, (width, height))   # the badge never grows past its maximum width


class LogoInThePictureStoreTests(SimpleTestCase):
    """The logo as the running app has it: a real Company field on the configured storage, which cannot be read as a file."""

    def setUp(self):
        self._forget()
        self.addCleanup(self._forget)
        self.company = Company(company_name='Sample Company', city='Hyderabad', state='Telangana', logo='company/sample_1.png')

    @staticmethod
    def _forget():
        _fetched_logo.cache_clear()
        cache.delete(LOGO_UNREACHABLE_KEY)

    @staticmethod
    def _answer(content: bytes, status: int = 200) -> requests.Response:
        response = requests.Response()
        response.status_code, response._content = status, content
        return response

    def _store(self, **kwargs):
        return mock.patch('apps.payroll.services_pdf_branding.requests.get', **kwargs)

    def test_the_logo_is_fetched_from_its_address_and_only_once(self):
        self.assertIsInstance(self.company.logo, FieldFile)
        with self._store(return_value=self._answer(_png())) as get:
            for _ in range(3):
                self.assertEqual(read_payslip_logo(self.company)[0], _png())
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], self.company.logo.url)

    def test_it_is_on_the_payslip_header(self):
        with self._store(return_value=self._answer(_png())):
            self.assertIsNotNone(services_payslip_pdf.company_header_details(self.company)['logo'])

    def test_a_new_logo_is_used_at_once(self):
        with self._store(side_effect=[self._answer(_png()), self._answer(_png(60, 60))]):
            read_company_logo(self.company)
            self.company.logo = 'company/sample_2.png'
            self.assertEqual(read_company_logo(self.company)[0], _png(60, 60))

    def test_when_the_store_does_not_answer_the_next_pdfs_do_not_wait_again(self):
        with self._store(side_effect=requests.ConnectTimeout('down')) as get, self.assertLogs('apps.payroll.services_pdf_branding', 'WARNING'):
            self.assertIsNone(read_company_logo(self.company))
            self.assertIsNone(read_company_logo(self.company))
        get.assert_called_once()
        cache.delete(LOGO_UNREACHABLE_KEY)   # a minute later
        with self._store(return_value=self._answer(_png())):
            self.assertIsNotNone(read_company_logo(self.company))

    def test_an_answer_that_is_no_usable_picture_leaves_the_logo_out(self):
        for answer in (self._answer(b'gone', 404), self._answer(b'<svg/>'), self._answer(b'x' * (MAX_LOGO_BYTES + 1))):
            self._forget()
            with self.subTest(answer.status_code), self._store(return_value=answer):
                self.assertIsNone(read_company_logo(self.company))


class StatementHeadersTests(SimpleTestCase):
    def _header_size(self, module, company, **ctx_extra):
        if module is services_payslip_pdf:
            return self._payslip_header_size(company)
        c, buffer = _canvas()
        ctx = SimpleNamespace(c=c, company=company, cycle=SimpleNamespace(cycle_start=datetime.date(2026, 10, 1)), fy_label='2025-26', y=module.PAGE_H, **ctx_extra)
        module._draw_header(ctx)
        c.showPage(); c.save()
        return len(buffer.getvalue())

    def _payslip_header_size(self, company):
        # The payslip's header is a flowable (services_payslip_pdf_layout.header), laid out in a frame instead of drawn at fixed points.
        services_payslip_pdf_layout.register_fonts()
        c, buffer = _canvas()
        document = SimpleNamespace(month_label='October 2026', pay_date='01-10-2026')
        flowables = services_payslip_pdf_layout.header(services_payslip_pdf.company_header_details(company), document)
        Frame(0, 0, *services_payslip_pdf.A4).addFromList(flowables, c)
        c.showPage(); c.save()
        return len(buffer.getvalue())

    def test_both_statements_produce_a_header_with_a_logo_and_without(self):
        for module in (services_payslip_pdf, services_form16_pdf):
            with_logo = self._header_size(module, _company(_png()))
            without_logo = self._header_size(module, _company(None))
            self.assertGreater(with_logo, without_logo, module.__name__)   # the picture is really in the file

    def test_a_broken_logo_does_not_break_either_statement(self):
        for module in (services_payslip_pdf, services_form16_pdf):
            self.assertGreater(self._header_size(module, _company(b'garbage')), 500, module.__name__)


class CompanyTitleTests(SimpleTestCase):
    def test_a_short_name_keeps_the_full_size(self):
        c, _ = _canvas()
        self.assertEqual(draw_company_title(c, 'Sria Infotech', 40, 780, 400), TITLE_SIZE)

    def test_a_long_name_shrinks_to_fit_and_never_passes_the_limit(self):
        c, _ = _canvas()
        size = draw_company_title(c, 'Sria Infotech Information Technology Services Private Limited', 40, 780, 300)
        self.assertLess(size, TITLE_SIZE)
        self.assertGreaterEqual(size, TITLE_MIN_SIZE)

    def test_a_name_too_long_even_at_the_smallest_size_is_cut_with_an_ellipsis(self):
        calls = []
        c, _ = _canvas()
        original = c.drawString
        c.drawString = lambda x, y, text, *a, **k: (calls.append(text), original(x, y, text, *a, **k))[1]
        draw_company_title(c, 'X' * 200, 40, 780, 200)
        self.assertTrue(calls[-1].endswith('...'))
        self.assertLessEqual(c.stringWidth(calls[-1], 'Helvetica-Bold', TITLE_MIN_SIZE), 200 - 40)
