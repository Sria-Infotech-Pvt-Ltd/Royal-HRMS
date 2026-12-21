"""Renders an employee's payslip PDF on demand from the payslip's stored (approved) figures. Nothing is persisted: no cycle-run step
builds or caches a file (the `payslip_pdf` FileField is never populated), so the employee's download and the dispatch email both call
payslip_pdf_file(), which keeps the same name, arguments and file name as before.

The work is split by concern:
    services_payslip_pdf_data    what is printed, read from the stored record (nothing is recalculated)
    services_payslip_pdf_format  rupee amounts in Indian grouping, the amount in words, dates, masked identifiers
    services_payslip_pdf_theme   design tokens: colours, fonts, sizes, paragraph styles
    services_payslip_pdf_icons   the outline icons, drawn as vector paths
    services_payslip_pdf_header  the header (logo, company details, PAYSLIP banner) and the brand accent bar
    services_payslip_pdf_panels  rounded sections, side-by-side sections, the earnings/deductions panels
    services_payslip_pdf_layout  the page, section by section
    this module                  the company's details, the running header and footer on every page, year to date, entry points
"""
from datetime import date, datetime
from io import BytesIO

from django.db.models import Sum
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import SimpleDocTemplate

from apps.accounts.models import Company
from apps.payroll.models import EmployeePayslip
from apps.payroll.services_payslip_pdf_data import build_payslip_document
from apps.payroll.services_payslip_pdf_format import DEFAULT_DATE_FORMAT, amount_in_words, format_date
from apps.payroll.services_payslip_pdf_icons import draw_icon
from apps.payroll.services_payslip_pdf_layout import (
    attendance_summary, earnings_and_deductions, employee_details, header, net_salary, register_fonts, ytd_and_employer,
)
from apps.payroll.services_payslip_pdf_theme import BORDER, NAVY, PAGE_MARGIN, REGULAR, SECONDARY, SEMIBOLD, fit_text
from apps.payroll.services_pdf_branding import logo_accent_colours, read_payslip_logo

__all__ = ['amount_in_words', 'company_header_details', 'payslip_pdf_file', 'payslip_ytd', 'render_payslip_pdf']

PAGE_W, PAGE_H = A4
TOP_MARGIN, BOTTOM_MARGIN = 12 * mm, 22 * mm
FOOTER_SIZE = 6.4
FOOTER_RULE, FOOTER_LINE_1, FOOTER_LINE_2 = 18 * mm, 13.2 * mm, 9.6 * mm
CONFIDENTIAL = 'CONFIDENTIAL — FOR EMPLOYEE USE ONLY'
DECLARATION = 'This computer-generated payslip does not require a physical signature.'


def _clean(company, field: str) -> str:
    return str(getattr(company, field, '') or '').strip()


def _country(company) -> str:
    """India for an Indian company (the default); a foreign company's country of registration when one is chosen."""
    if _clean(company, 'jurisdiction') != 'foreign':
        return 'India'
    if _clean(company, 'country_of_registration') in ('', 'other'):
        return ''
    display = getattr(company, 'get_country_of_registration_display', None)
    return display() if callable(display) else ''


def company_header_details(company) -> dict:
    """The employer's name, location (city, state, country), email and website (each only when on record), its logo with the
    transparent margin trimmed, the brand colours taken from that logo, the payroll-queries email and the date format."""
    if company is None:
        return {'name': '', 'location': '', 'email': '', 'website': '', 'logo': None, 'accents': (), 'support_email': '',
                'date_format': DEFAULT_DATE_FORMAT}
    logo = read_payslip_logo(company)
    return {
        'name': _clean(company, 'company_name'),
        'location': ', '.join(filter(None, [_clean(company, 'city'), _clean(company, 'state'), _country(company)])),
        'email': _clean(company, 'primary_email'),
        'website': _clean(company, 'website'),
        'logo': logo,
        'accents': logo_accent_colours(logo[0]) if logo else (),
        'support_email': _clean(company, 'support_email') or _clean(company, 'primary_email'),
        'date_format': _clean(company, 'date_format') or DEFAULT_DATE_FORMAT,
    }


# ─── Header and footer on every page ─────────────────────────────────────────

def _running_header(c, furniture: dict) -> None:
    """Continuation pages: a short running header, so a second page is never mistaken for someone else's."""
    half_width = (PAGE_W - 2 * PAGE_MARGIN) / 2 - 4 * mm
    c.setFont(REGULAR, 7)
    c.setFillColor(SECONDARY)
    c.drawString(PAGE_MARGIN, PAGE_H - 7 * mm, fit_text(furniture['running_left'], REGULAR, 7, half_width))
    # A long name is shortened; the employee ID after it never is.
    code = f'  ·  {furniture["employee_code"]}' if furniture['employee_code'] else ''
    name = fit_text(furniture['employee_name'], REGULAR, 7, half_width - c.stringWidth(code, REGULAR, 7))
    c.drawRightString(PAGE_W - PAGE_MARGIN, PAGE_H - 7 * mm, name + code)
    c.line(PAGE_MARGIN, PAGE_H - 9 * mm, PAGE_W - PAGE_MARGIN, PAGE_H - 9 * mm)


def _footer(c, furniture: dict, page: int, total_pages: int) -> None:
    """Three parts: confidentiality (left), the declaration and payroll contact (middle), AIRA, the generated date and the page
    number (right). The employer's branding stays at the top; AIRA is named small, as the software."""
    left, right = PAGE_MARGIN, PAGE_W - PAGE_MARGIN
    c.line(left, FOOTER_RULE, right, FOOTER_RULE)
    middle_y = (FOOTER_LINE_1 + FOOTER_LINE_2) / 2
    draw_icon(c, 'lock', left, middle_y - 0.9 * mm, 3 * mm, NAVY, stroke=0.6)
    c.setFont(SEMIBOLD, FOOTER_SIZE)
    c.setFillColor(NAVY)
    c.drawString(left + 4.4 * mm, middle_y - 0.8 * mm, CONFIDENTIAL)
    left_end = left + 4.4 * mm + c.stringWidth(CONFIDENTIAL, SEMIBOLD, FOOTER_SIZE)

    generated = f'Generated on {furniture["generated_on"]}  ·  Page {page} of {total_pages}'
    c.setFillColor(SECONDARY)
    c.drawRightString(right, FOOTER_LINE_1, 'Powered by AIRA HRMS')
    c.setFont(REGULAR, FOOTER_SIZE)
    c.drawRightString(right, FOOTER_LINE_2, generated)
    right_start = right - max(c.stringWidth(generated, REGULAR, FOOTER_SIZE), c.stringWidth('Powered by AIRA HRMS', SEMIBOLD, FOOTER_SIZE))

    centre, room = (left_end + right_start) / 2, right_start - left_end - 8 * mm
    c.drawCentredString(centre, FOOTER_LINE_1, fit_text(DECLARATION, REGULAR, FOOTER_SIZE, room))
    if furniture['queries']:
        c.drawCentredString(centre, FOOTER_LINE_2, fit_text(f'Payroll queries: {furniture["queries"]}', REGULAR, FOOTER_SIZE, room))


def _draw_page_furniture(c, furniture: dict, total_pages: int) -> None:
    page = c.getPageNumber()
    c.saveState()
    c.setStrokeColor(BORDER)
    c.setLineWidth(0.6)
    if page > 1:
        _running_header(c, furniture)
    _footer(c, furniture, page, total_pages)
    c.restoreState()


def _canvas_maker(furniture: dict):
    class PayslipCanvas(pdfcanvas.Canvas):
        """Holds every page until the end, so each footer can say "Page n of N"."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._held_pages = []

        def showPage(self):
            self._held_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            for page_state in self._held_pages:
                self.__dict__.update(page_state)
                _draw_page_furniture(self, furniture, len(self._held_pages))
                super().showPage()
            super().save()

    return PayslipCanvas


# ─── Entry points ────────────────────────────────────────────────────────────

def render_payslip_pdf(payslip: EmployeePayslip, ytd: dict | None = None) -> bytes:
    """The payslip as PDF bytes. `ytd` is payslip_ytd()'s result; without it the year-to-date section is left out rather than filled
    with this month's figures."""
    register_fonts()
    details = company_header_details(Company.objects.first())
    document = build_payslip_document(payslip, ytd=ytd, date_format=details['date_format'])
    story = [
        *header(details, document), *employee_details(document), *attendance_summary(document),
        *earnings_and_deductions(document), *net_salary(document), *ytd_and_employer(document),
    ]
    furniture = {
        'running_left': '  ·  '.join(filter(None, [details['name'], f'Payslip {document.month_label}'])),
        'employee_name': document.employee_name,
        'employee_code': document.employee_code,
        'queries': details['support_email'],
        'generated_on': format_date(timezone.localdate(), details['date_format']),
    }
    buffer = BytesIO()
    # SimpleDocTemplate's frame adds 6 pt of padding inside the margins; taking it off the margins puts the content exactly 10 mm in,
    # level with the footer rule drawn on the canvas.
    frame_padding = 6
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=PAGE_MARGIN - frame_padding, rightMargin=PAGE_MARGIN - frame_padding,
        topMargin=TOP_MARGIN - frame_padding, bottomMargin=BOTTOM_MARGIN - frame_padding,
        title=f'Payslip {document.month_label}', author=details['name'], subject='Payslip', creator='AIRA HRMS',
        initialFontName=REGULAR,   # reportlab starts each page in Helvetica, which is never embedded; use the embedded font instead
    )
    doc.build(story, canvasmaker=_canvas_maker(furniture))
    return buffer.getvalue()


def payslip_ytd(payslip: EmployeePayslip) -> dict:
    """Year-to-date totals for the company's financial year this payslip falls in, up to and including it: the same payslips the
    frontend's computeYtd() adds up on the Payslips screen."""
    from apps.accounts.utils import get_company_financial_year_config, get_fy_start_year

    start_month_name = get_company_financial_year_config()['financial_year_start_month']
    start_month = datetime.strptime(start_month_name, '%B').month
    fy_start_year = get_fy_start_year(payslip.cycle.cycle_start, start_month_name)
    fy_start_date = date(fy_start_year, start_month, 1)
    ytd_qs = EmployeePayslip.objects.filter(
        employee_id=payslip.employee_id, cycle__cycle_start__gte=fy_start_date,
        cycle__cycle_start__lte=payslip.cycle.cycle_start,
    )
    totals = ytd_qs.aggregate(
        gross=Sum('gross_earnings'), net=Sum('net_pay'), income_tax=Sum('income_tax'), total_deductions=Sum('total_deductions'),
    )
    fy_label = f'FY {fy_start_year}' if start_month == 1 else f'FY {fy_start_year}-{str(fy_start_year + 1)[2:]}'
    return {
        'gross': totals['gross'] or 0,
        'net': totals['net'] or 0,
        'income_tax': totals['income_tax'] or 0,
        'total_deductions': totals['total_deductions'] or 0,
        'periods': ytd_qs.count(),
        'period_label': f'{fy_start_date:%B %Y} – {payslip.cycle.cycle_start:%B %Y} ({fy_label})',
        'fy_label': fy_label,
        'range_label': f'{fy_start_date:%b %Y} – {payslip.cycle.cycle_start:%b %Y}',
    }


def payslip_pdf_file(payslip: EmployeePayslip) -> tuple[str, bytes]:
    """(filename, PDF bytes) for one payslip: what the employee downloads and what the dispatch email attaches."""
    return f'payslip-{payslip.cycle.cycle_start.strftime("%Y-%m")}.pdf', render_payslip_pdf(payslip, ytd=payslip_ytd(payslip))
