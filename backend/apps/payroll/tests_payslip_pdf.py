"""The payslip PDF: every amount printed exactly as stored, Indian formatting, masking, the layout cases (logo, no logo, unreadable
logo, long names, many components, zero deductions), where each stored line is placed, and the logo handling (trimmed margin, brand
colours taken from the logo). Synthetic data only; no database."""
import datetime
import io
import re
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from PIL import Image
from pypdf import PdfReader

from apps.payroll import services_payslip_pdf
from apps.payroll.services_payslip_pdf_data import build_payslip_document, deduction_lines, earnings_lines
from apps.payroll.services_payslip_pdf_format import (
    amount_in_words, format_day_count, format_days, format_inr, format_long_date, mask_identifier,
)
from apps.payroll.services_payslip_pdf_header import website_url
from apps.payroll.services_pdf_branding import logo_accent_colours, trim_transparent_padding

ACCOUNT, PAN, AADHAAR = '001234567890', 'ABCDE1234F', '999999990019'
# A historical run calculated with attendance (its payslip below carries loss of pay); a run created now is attendance free.
CYCLE = SimpleNamespace(cycle_start=datetime.date(2026, 9, 1), cycle_end=datetime.date(2026, 9, 30), pay_date=datetime.date(2026, 10, 1),
                        payroll_method='attendance_based')


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new('RGBA', (300, 100), (23, 43, 73, 255)).save(buffer, format='PNG')
    return buffer.getvalue()


class _Logo:
    def __init__(self, data):
        self.data = data

    def open(self, mode='rb'):
        return io.BytesIO(self.data)

    def __bool__(self):
        return True


def _company(logo=None):
    return SimpleNamespace(
        company_name='Example Technologies Pvt Ltd', address='Plot 1, Example Park', city='Hyderabad', state='Telangana',
        pin_code='500081', primary_email='hr@example.com', website='www.example.com', cin='', support_email='payroll@example.com',
        date_format='DD-MM-YYYY', logo=_Logo(logo) if logo is not None else None,
    )


def _employee(with_profile=True, name='Asha Example'):
    profile = SimpleNamespace(bank_name='Example Bank', account_number=ACCOUNT, pan_number=PAN, uan_number='100000000001',
                              pf_number='', esi_number='', aadhaar_number=AADHAAR) if with_profile else None
    return SimpleNamespace(full_name=name, employee_id='EMP-0001', designation='Analyst', department='Finance',
                           date_of_joining=datetime.date(2024, 1, 15), work_location='', branch='Hyderabad',
                           employee_type='Permanent', profile=profile)


def _payslip(**overrides):
    """Engine shape: gross = basic + HRA + special + other earnings; adjustments are added in net pay."""
    values = dict(
        pk='payslip-1', employee=_employee(), cycle=CYCLE, basic=Decimal('30000.00'), hra=Decimal('15000.00'),
        special_allowance=Decimal('12000.00'), other_earnings={'Conveyance': 1600.0}, other_deductions={'Canteen': 750.0},
        reimbursements=Decimal('0'), bonus=Decimal('0'), bonus_breakdown=[], gross_earnings=Decimal('58600.00'),
        total_working_days=22, lop_days=Decimal('1.5'), lop_deduction=Decimal('3995.45'), pf_employee=Decimal('1800.00'),
        pf_employer=Decimal('1800.00'), esi_employee=Decimal('0'), esi_employer=Decimal('0'), pt_deduction=Decimal('200.00'),
        lwf_employee=Decimal('0'), lwf_employer=Decimal('0'), income_tax=Decimal('2416.67'),
        adjustments_earning=Decimal('1000.00'), adjustments_deduction=Decimal('0'),
        total_deductions=Decimal('9162.12'), net_pay=Decimal('50437.88'),
        # The model's defaults for the fields the payroll engine adds: a record calculated before it (no EPF/EPS split).
        vpf_employee=Decimal('0'), pf_eps_employer=Decimal('0'), pf_epf_employer=Decimal('0'), calculation_version='',
    )
    values.update(overrides)
    return SimpleNamespace(**values)


YTD = {'gross': Decimal('351600.00'), 'net': Decimal('301234.56'), 'income_tax': Decimal('14500.02'),
       'total_deductions': Decimal('51365.44'), 'periods': 6, 'period_label': 'April 2026 – September 2026 (FY 2026-27)'}


def _render(slip, company=None, ytd=YTD):
    with mock.patch.object(services_payslip_pdf, 'Company') as company_model:
        company_model.objects.first.return_value = company or _company()
        pdf = services_payslip_pdf.render_payslip_pdf(slip, ytd=ytd)
    reader = PdfReader(io.BytesIO(pdf))
    return pdf, reader, [page.extract_text() for page in reader.pages]


def _printed_amounts(text: str) -> set:
    return {Decimal(m.replace(',', '')) for m in re.findall(r'(?<![\d.,])\d{1,3}(?:,\d{2,3})*\.\d{2}(?!\d)', text)}


class FormatTests(SimpleTestCase):
    def test_amounts_use_indian_digit_grouping_and_two_decimals(self):
        self.assertEqual(format_inr(Decimal('12345678.9')), '₹1,23,45,678.90')
        self.assertEqual(format_inr(999), '₹999.00')
        self.assertEqual(format_inr(100000, with_symbol=False), '1,00,000.00')
        self.assertEqual(format_inr(1234.5), '₹1,234.50')   # a float from a JSON component map
        self.assertEqual(format_inr(Decimal('-1500.5')), '-₹1,500.50')

    def test_amount_in_words_uses_indian_numbering_and_keeps_the_paise(self):
        self.assertEqual(
            amount_in_words(Decimal('128450.50')), 'Rupees One Lakh Twenty-Eight Thousand Four Hundred Fifty and Fifty Paise Only',
        )
        self.assertEqual(amount_in_words(Decimal('100000')), 'Rupees One Lakh Only')
        self.assertEqual(amount_in_words(0), 'Rupees Zero Only')
        self.assertEqual(
            amount_in_words(Decimal('99999999.99')),
            'Rupees Nine Crore Ninety-Nine Lakh Ninety-Nine Thousand Nine Hundred Ninety-Nine and Ninety-Nine Paise Only',
        )

    def test_days_print_without_trailing_zeros(self):
        self.assertEqual([format_days(26), format_days(Decimal('1.5')), format_days(Decimal('2.0'))], ['26', '1.5', '2'])

    def test_paid_and_lop_days_keep_their_fractions_to_two_decimals(self):
        self.assertEqual([format_day_count(26), format_day_count(Decimal('20.5')), format_day_count(0)], ['26.00', '20.50', '0.00'])

    def test_the_pay_date_is_written_out_in_full(self):
        self.assertEqual(format_long_date(datetime.date(2026, 10, 1)), '1 October 2026')
        self.assertEqual(format_long_date(None), '')

    def test_only_a_well_formed_website_becomes_a_link(self):
        self.assertEqual(website_url('www.example.com'), 'https://www.example.com')
        self.assertEqual(website_url('https://example.com/careers'), 'https://example.com/careers')
        self.assertEqual([website_url('not a site'), website_url('javascript:alert(1)'), website_url('')], ['', '', ''])

    def test_identifiers_show_only_the_last_four_characters(self):
        self.assertEqual(mask_identifier(ACCOUNT), 'XXXX7890')
        self.assertEqual(mask_identifier(PAN), 'XXXX234F')
        self.assertEqual(mask_identifier(' 0012 3456 '), 'XXXX3456')
        self.assertEqual([mask_identifier('123'), mask_identifier(None)], ['', ''])


class StoredTotalsPlacementTests(SimpleTestCase):
    def test_engine_shape_adds_adjustments_outside_gross_and_lists_structure_deductions(self):
        slip = _payslip()
        lines, outside_gross = earnings_lines(slip)
        self.assertEqual(outside_gross, Decimal('1000.00'))
        self.assertEqual(sum(line.amount for line in lines), slip.gross_earnings)
        self.assertEqual(sum(line.amount for line in deduction_lines(slip)), slip.total_deductions)

    def test_hr_edit_shape_counts_adjustments_in_gross_and_leaves_out_deductions_the_total_did_not_count(self):
        gross = Decimal('58600.00') + Decimal('2000.00') + Decimal('1000.00')
        total = Decimal('8412.12')   # without the 750.00 canteen deduction, as the HR edit stores it
        slip = _payslip(reimbursements=Decimal('2000.00'), gross_earnings=gross, total_deductions=total, net_pay=gross - total)
        lines, outside_gross = earnings_lines(slip)
        self.assertEqual((outside_gross, sum(line.amount for line in lines)), (Decimal('0'), gross))
        self.assertIn('Adjustments & Arrears', [line.label for line in lines])   # counted in gross: an earnings line
        self.assertNotIn('Canteen', [line.label for line in deduction_lines(slip)])

    def test_typed_bonus_entries_are_listed_when_they_add_up_to_the_stored_bonus(self):
        breakdown = [{'type': 'Performance', 'amount': '3000.00'}, {'type': 'Festival', 'amount': '2000.00'}]
        labels = [line.label for line in earnings_lines(_payslip(bonus=Decimal('5000.00'), bonus_breakdown=breakdown))[0]]
        self.assertIn('Bonus – Performance', labels)
        labels = [line.label for line in earnings_lines(_payslip(bonus=Decimal('4000.00'), bonus_breakdown=breakdown))[0]]
        self.assertIn('Bonus', labels)

    def test_a_record_that_does_not_add_up_is_logged_by_id_only_and_its_stored_totals_are_printed(self):
        slip = _payslip(net_pay=Decimal('12345.67'))
        with self.assertLogs('apps.payroll.services_payslip_pdf_data', 'WARNING') as logs:
            document = build_payslip_document(slip, ytd=None, date_format='DD-MM-YYYY')
        self.assertEqual(document.net_pay, Decimal('12345.67'))
        self.assertIn('payslip-1', logs.output[0])
        self.assertNotRegex(logs.output[0], r'\d+\.\d{2}')   # no amount in the log


class DocumentTests(SimpleTestCase):
    def test_core_details_keep_their_place_with_a_dash_and_identifiers_are_masked(self):
        fields = build_payslip_document(_payslip(), ytd=None, date_format='DD-MM-YYYY').employee_fields
        self.assertEqual([label for label, _ in fields][:10], [
            'Employee Name', 'Employee ID', 'Designation', 'Department', 'Work Location', 'Date of Joining', 'PF Number', 'UAN',
            'Bank Name', 'Account Number'])
        fields = dict(fields)
        self.assertEqual((fields['Account Number'], fields['PAN']), ('XXXX7890', 'XXXX234F'))
        self.assertEqual(fields['PF Number'], '—')   # empty on record: a dash, so the grid keeps its shape
        self.assertNotIn('ESI Number', fields)        # optional and empty on record: left out
        self.assertNotIn(AADHAAR, ' '.join(fields.values()))
        bare = dict(build_payslip_document(_payslip(employee=_employee(with_profile=False)), ytd=None, date_format='DD-MM-YYYY').employee_fields)
        self.assertEqual({bare[label] for label in ('Bank Name', 'Account Number', 'UAN', 'PF Number')}, {'—'})
        self.assertNotIn('PAN', bare)

    def test_attendance_shows_the_pay_month_and_working_days_not_calendar_days_and_no_pay_period(self):
        attendance = build_payslip_document(_payslip(), ytd=None, date_format='DD-MM-YYYY').attendance
        self.assertEqual([label for label, _ in attendance], ['Pay Month', 'Working Days', 'Paid Days', 'Loss of Pay (LOP) Days'])
        attendance = dict(attendance)
        self.assertEqual(attendance['Pay Month'], 'September 2026')
        self.assertEqual((attendance['Working Days'], attendance['Loss of Pay (LOP) Days'], attendance['Paid Days']), ('22', '1.50', '20.50'))


class RenderTests(SimpleTestCase):
    def test_every_printed_amount_comes_from_the_stored_record(self):
        slip = _payslip()
        _, _, pages = _render(slip)
        text = '\n'.join(pages)
        stored = {slip.basic, slip.hra, slip.special_allowance, Decimal('1600.00'), Decimal('750.00'), slip.gross_earnings,
                  slip.lop_deduction, slip.pf_employee, slip.pt_deduction, slip.income_tax,
                  slip.total_deductions, slip.net_pay, slip.pf_employer, *(YTD[key] for key in ('gross', 'net', 'income_tax'))}
        days = {Decimal('20.50'), Decimal('1.50')}   # paid and LOP days, printed to two decimals
        self.assertEqual(_printed_amounts(text), stored | days)   # so the 1,000.00 adjustment paid outside gross is not printed
        self.assertNotIn('Adjustments & Arrears', text)   # paid outside gross: left out by product decision (net pay includes it)
        self.assertNotIn('Gratuity', text)   # an accrual, not pay: never printed
        self.assertIn(amount_in_words(slip.net_pay), ' '.join(text.split()))
        self.assertIn('₹50,437.88', text)

    def test_one_page_with_embedded_fonts_footer_and_no_watermark(self):
        _, reader, pages = _render(_payslip())
        self.assertEqual(len(pages), 1)
        self.assertIn('Page 1 of 1', pages[0])
        self.assertEqual(pages[0].count('CONFIDENTIAL'), 1)   # the footer line only: no diagonal watermark
        self.assertIn('CONFIDENTIAL — FOR EMPLOYEE USE ONLY', pages[0])
        for heading in ('EMPLOYEE & PAYROLL DETAILS', 'ATTENDANCE & PAYMENT SUMMARY', 'EARNINGS & DEDUCTIONS', 'NET SALARY PAYABLE',
                        'AMOUNT IN WORDS', 'YEAR-TO-DATE SUMMARY', 'EMPLOYER CONTRIBUTIONS', 'PAYSLIP'):
            self.assertIn(heading, pages[0])   # letter-spaced headings still extract as words
        self.assertNotIn('Calendar days', pages[0])
        self.assertNotIn('Payslip No', pages[0])   # no payslip number exists on record, so none is invented
        self.assertNotIn('Pay Period', pages[0])   # left out of the attendance summary by request
        for font in reader.pages[0]['/Resources']['/Font'].values():
            font = font.get_object()
            if '/DescendantFonts' in font:
                font = font['/DescendantFonts'][0].get_object()
            self.assertIn('/FontFile2', font['/FontDescriptor'].get_object(), font['/BaseFont'])   # an embedded TrueType subset

    def test_full_bank_account_pan_and_aadhaar_never_appear(self):
        text = '\n'.join(_render(_payslip())[2])
        self.assertIn('XXXX7890', text)
        for secret in (ACCOUNT, PAN, AADHAAR):
            self.assertNotIn(secret, text)

    def test_logo_no_logo_and_an_unreadable_logo_all_produce_the_payslip(self):
        with_logo = _render(_payslip(), _company(_png()))[0]
        without_logo = _render(_payslip(), _company())[0]
        broken = _render(_payslip(), _company(b'not an image'))[2][0]
        self.assertGreater(len(with_logo), len(without_logo))
        self.assertIn('Example Technologies Pvt Ltd', broken)

    def test_many_components_continue_on_a_second_page_with_the_table_heading_and_employee_repeated(self):
        earnings = {f'Site allowance {i:02d} for client location and on-call support': 100.0 for i in range(40)}
        slip = _payslip(
            other_earnings=earnings, gross_earnings=Decimal('61000.00'), net_pay=Decimal('52837.88'), employee=_employee(name='A' * 60),
        )
        pages = _render(slip)[2]
        self.assertGreater(len(pages), 1)
        self.assertIn('EARNINGS & DEDUCTIONS (CONTINUED)', pages[1])
        self.assertIn('EMP-0001', pages[1])
        self.assertIn('Gross Earnings', pages[-1])   # the totals print once, at the end
        self.assertIn(f'Page 2 of {len(pages)}', pages[1])

    def test_zero_deductions_and_no_year_to_date(self):
        slip = _payslip(other_deductions={}, lop_days=Decimal('0'), lop_deduction=Decimal('0'), pf_employee=Decimal('0'),
                        pt_deduction=Decimal('0'), income_tax=Decimal('0'), total_deductions=Decimal('0'), net_pay=Decimal('59600.00'))
        text = '\n'.join(_render(slip, ytd=None)[2])
        self.assertIn('No deductions this period', text)
        self.assertNotIn('YEAR-TO-DATE', text)

    def test_header_shows_city_state_country_and_links_the_email_and_website(self):
        _, reader, pages = _render(_payslip())
        self.assertIn('Hyderabad, Telangana, India', pages[0])
        self.assertIn('1 October 2026', pages[0])   # the pay date, written out
        links = {annotation.get_object()['/A']['/URI'] for annotation in reader.pages[0]['/Annots']}
        self.assertEqual(links, {'mailto:hr@example.com', 'https://www.example.com'})


def _logo_png(size=(200, 200), margin=0, quadrants=False, colour=(23, 43, 73, 255)) -> bytes:
    """A synthetic logo: a block of colour (or four coloured blocks: blue left, magenta top, yellow right, green bottom)
    inside a fully transparent margin."""
    image = Image.new('RGBA', (size[0] + 2 * margin, size[1] + 2 * margin), (0, 0, 0, 0))
    if quadrants:
        half_w, half_h, third = size[0] // 2, size[1] // 2, size[0] // 3
        blocks = [((0, half_h - 20), (0, 159, 227)), ((half_w - 20, 0), (236, 0, 125)),
                  ((size[0] - third, half_h - 20), (255, 184, 0)), ((half_w - 20, size[1] - third), (0, 155, 77))]
        for (x, y), rgb in blocks:
            image.paste((*rgb, 255), (margin + x, margin + y, margin + x + 40, margin + y + 40))
    else:
        image.paste(colour, (margin, margin, margin + size[0], margin + size[1]))
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return buffer.getvalue()


class LogoBrandingTests(SimpleTestCase):
    def test_the_transparent_margin_is_trimmed_and_the_artwork_kept_exactly(self):
        logo = _logo_png(size=(120, 60), margin=50)
        trimmed = Image.open(io.BytesIO(trim_transparent_padding(logo)))
        self.assertEqual(trimmed.size, (120, 60))
        self.assertEqual(trimmed.getpixel((0, 0)), (23, 43, 73, 255))

    def test_a_logo_without_transparency_or_margin_is_used_as_uploaded(self):
        opaque = io.BytesIO()
        Image.new('RGB', (80, 40), (255, 255, 255)).save(opaque, format='PNG')
        for data in (opaque.getvalue(), _logo_png(margin=0)):
            self.assertEqual(trim_transparent_padding(data), data)

    def test_a_multi_colour_logo_gives_its_colours_in_order_around_the_mark(self):
        colours = logo_accent_colours(_logo_png(quadrants=True, margin=10))
        self.assertEqual(colours, ('#009FE3', '#EC007D', '#FFB800', '#009B4D'))   # left, top, right, bottom

    def test_a_one_colour_or_unreadable_logo_gives_no_brand_colours(self):
        self.assertEqual(logo_accent_colours(_logo_png(colour=(200, 30, 30, 255))), ())
        with self.assertLogs('apps.payroll.services_pdf_branding', 'WARNING'):
            self.assertEqual(logo_accent_colours(b'not an image'), ())
