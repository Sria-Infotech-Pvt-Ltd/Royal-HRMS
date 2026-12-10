"""The payslip PDF: every amount printed exactly as stored, Indian formatting, masking, the layout cases (logo, no logo, unreadable
logo, long names, many components, zero deductions) and where each stored line is placed. Synthetic data only; no database."""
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
from apps.payroll.services_payslip_pdf_format import amount_in_words, format_days, format_inr, mask_identifier

ACCOUNT, PAN, AADHAAR = '001234567890', 'ABCDE1234F', '999999990019'
CYCLE = SimpleNamespace(cycle_start=datetime.date(2026, 9, 1), cycle_end=datetime.date(2026, 9, 30), pay_date=datetime.date(2026, 10, 1))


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
        pin_code='500081', primary_email='hr@example.com', website='', cin='', support_email='payroll@example.com',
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
    )
    values.update(overrides)
    return SimpleNamespace(**values)


YTD = {'gross': Decimal('351600.00'), 'net': Decimal('301234.56'), 'income_tax': Decimal('14500.02'),
       'total_deductions': Decimal('51365.44'), 'periods': 6, 'period_label': 'April 2026 – September 2026 (FY 2026-27)'}


def _render(slip, company=None, ytd=YTD, gratuity_rate=Decimal('4.81')):
    with mock.patch.object(services_payslip_pdf, 'Company') as company_model, \
            mock.patch.object(services_payslip_pdf, 'PayrollSettings') as settings_model:
        company_model.objects.first.return_value = company or _company()
        settings_model.objects.first.return_value = SimpleNamespace(gratuity_rate=gratuity_rate)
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
            document = build_payslip_document(slip, gratuity_rate=0, ytd=None, date_format='DD-MM-YYYY')
        self.assertEqual(document.net_pay, Decimal('12345.67'))
        self.assertIn('payslip-1', logs.output[0])
        self.assertNotRegex(logs.output[0], r'\d+\.\d{2}')   # no amount in the log


class DocumentTests(SimpleTestCase):
    def test_missing_details_are_left_out_and_identifiers_are_masked(self):
        fields = dict(build_payslip_document(_payslip(), gratuity_rate=0, ytd=None, date_format='DD-MM-YYYY').employee_fields)
        self.assertEqual((fields['Account number'], fields['PAN']), ('XXXX7890', 'XXXX234F'))
        self.assertNotIn('PF number', fields)   # empty on record
        self.assertNotIn(AADHAAR, ' '.join(fields.values()))
        bare = build_payslip_document(_payslip(employee=_employee(with_profile=False)), gratuity_rate=0, ytd=None, date_format='DD-MM-YYYY')
        self.assertFalse({'Bank', 'Account number', 'PAN', 'UAN'} & set(dict(bare.employee_fields)))

    def test_attendance_uses_working_days_not_calendar_days(self):
        attendance = dict(build_payslip_document(_payslip(), gratuity_rate=0, ytd=None, date_format='DD-MM-YYYY').attendance)
        self.assertEqual((attendance['Working days'], attendance['Loss of pay (LOP) days'], attendance['Paid days']), ('22', '1.5', '20.5'))


class RenderTests(SimpleTestCase):
    def test_every_printed_amount_comes_from_the_stored_record(self):
        slip = _payslip()
        _, _, pages = _render(slip)
        text = '\n'.join(pages)
        gratuity = Decimal('1443.00')   # 30,000.00 basic x 4.81 %
        stored = {slip.basic, slip.hra, slip.special_allowance, Decimal('1600.00'), Decimal('750.00'), slip.gross_earnings,
                  slip.lop_deduction, slip.pf_employee, slip.pt_deduction, slip.income_tax, slip.adjustments_earning,
                  slip.total_deductions, slip.net_pay, slip.pf_employer, gratuity, slip.pf_employer + gratuity,
                  *(YTD[key] for key in ('gross', 'net', 'income_tax', 'total_deductions'))}
        self.assertEqual(_printed_amounts(text), stored)
        self.assertIn(amount_in_words(slip.net_pay), ' '.join(text.split()))
        self.assertIn('₹50,437.88', text)

    def test_one_page_with_embedded_fonts_footer_and_no_watermark(self):
        _, reader, pages = _render(_payslip())
        self.assertEqual(len(pages), 1)
        self.assertIn('Page 1 of 1', pages[0])
        self.assertIn('Confidential – For Employee Use Only', pages[0])
        self.assertNotIn('CONFIDENTIAL', pages[0])
        self.assertNotIn('Calendar days', pages[0])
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
        self.assertIn('Earnings', pages[1])
        self.assertIn('EMP-0001', pages[1])
        self.assertIn(f'Page 2 of {len(pages)}', pages[1])

    def test_zero_deductions_and_no_year_to_date(self):
        slip = _payslip(other_deductions={}, lop_days=Decimal('0'), lop_deduction=Decimal('0'), pf_employee=Decimal('0'),
                        pt_deduction=Decimal('0'), income_tax=Decimal('0'), total_deductions=Decimal('0'), net_pay=Decimal('59600.00'))
        text = '\n'.join(_render(slip, ytd=None)[2])
        self.assertIn('No deductions this period', text)
        self.assertNotIn('YEAR TO DATE', text)
