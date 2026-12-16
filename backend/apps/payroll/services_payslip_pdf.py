"""Renders an employee's payslip PDF on demand from the payslip's stored (approved) figures. Nothing is persisted: no cycle-run step
builds or caches a file (the `payslip_pdf` FileField is never populated), so the employee's download and the dispatch email both call
payslip_pdf_file(), which keeps the same name, arguments and file name as before.

The work is split by concern:
    services_payslip_pdf_data    what is printed, read from the stored record (nothing is recalculated)
    services_payslip_pdf_format  rupee amounts in Indian grouping, the amount in words, dates, masked identifiers
    services_payslip_pdf_layout  fonts, colours and the page sections
    this module                  the company's header details, the header/footer on every page, year to date, entry points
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
from apps.payroll.models import EmployeePayslip, PayrollSettings
from apps.payroll.services_payslip_pdf_data import build_payslip_document
from apps.payroll.services_payslip_pdf_format import DEFAULT_DATE_FORMAT, amount_in_words, format_date
from apps.payroll.services_payslip_pdf_layout import (
    BORDER, MUTED, REGULAR, SECONDARY, SEMIBOLD, detail_grid, earnings_and_deductions, header, net_salary,
    register_fonts, section_heading, ytd_and_employer,
)
from apps.payroll.services_pdf_branding import read_company_logo

__all__ = ['amount_in_words', 'company_header_details', 'payslip_pdf_file', 'payslip_ytd', 'render_payslip_pdf']

PAGE_W, PAGE_H = A4
SIDE_MARGIN, TOP_MARGIN, BOTTOM_MARGIN = 16 * mm, 16 * mm, 22 * mm
FOOTER_SIZE = 6.9


def _clean(company, field: str) -> str:
    return str(getattr(company, field, '') or '').strip()


def _gstin(company) -> str:
    """The GSTIN registered in the company's own state; with no such match, the only one on record. Several and none matching: left
    out rather than guessing which registration the payslip belongs to."""
    registrations = getattr(company, 'gst_registrations', None)
    if registrations is None:
        return ''
    rows = [(gstin.strip(), (state or '').strip().lower()) for gstin, state in registrations.values_list('gstin', 'state') if gstin]
    home_state = _clean(company, 'state').lower()
    matching = [gstin for gstin, state in rows if home_state and state == home_state]
    if matching:
        return matching[0]
    return rows[0][0] if len(rows) == 1 else ''


def company_header_details(company) -> dict:
    """The employer's name, address and contact/registration lines (each only when on record), its logo and date format."""
    if company is None:
        return {'name': '', 'lines': [], 'logo': None, 'support_email': '', 'date_format': DEFAULT_DATE_FORMAT}
    street = ', '.join(part.strip() for part in _clean(company, 'address').splitlines() if part.strip())
    locality = ', '.join(filter(None, [_clean(company, 'city'), _clean(company, 'state')]))
    pin_code = _clean(company, 'pin_code')
    if pin_code:
        locality = f'{locality} – {pin_code}' if locality else pin_code
    cin, gstin = _clean(company, 'cin'), _gstin(company)
    lines = [
        street,
        locality,
        '  ·  '.join(filter(None, [_clean(company, 'primary_email'), _clean(company, 'website')])),
        '  ·  '.join(filter(None, [f'CIN: {cin}' if cin else '', f'GSTIN: {gstin}' if gstin else ''])),
    ]
    return {
        'name': _clean(company, 'company_name'),
        'lines': [line for line in lines if line],
        'logo': read_company_logo(company),
        'support_email': _clean(company, 'support_email') or _clean(company, 'primary_email'),
        'date_format': _clean(company, 'date_format') or DEFAULT_DATE_FORMAT,
    }


# ─── Header and footer on every page ─────────────────────────────────────────

def _fit(c, text: str, font: str, size: float, max_width: float) -> str:
    """`text`, cut with an ellipsis if it would be wider than `max_width`."""
    if c.stringWidth(text, font, size) <= max_width:
        return text
    while len(text) > 1 and c.stringWidth(text + '…', font, size) > max_width:
        text = text[:-1].rstrip()
    return text + '…'


def _draw_page_furniture(c, furniture: dict, total_pages: int) -> None:
    page = c.getPageNumber()
    half_width = (PAGE_W - 2 * SIDE_MARGIN) / 2 - 4 * mm
    c.saveState()
    c.setStrokeColor(BORDER)
    c.setLineWidth(0.5)
    if page > 1:   # a short running header, so a continuation page is never mistaken for someone else's
        c.setFont(REGULAR, 7)
        c.setFillColor(MUTED)
        c.drawString(SIDE_MARGIN, PAGE_H - 10 * mm, _fit(c, furniture['running_left'], REGULAR, 7, half_width))
        # A long name is shortened; the employee ID after it never is.
        code = f'  ·  {furniture["employee_code"]}' if furniture['employee_code'] else ''
        name = _fit(c, furniture['employee_name'], REGULAR, 7, half_width - c.stringWidth(code, REGULAR, 7))
        c.drawRightString(PAGE_W - SIDE_MARGIN, PAGE_H - 10 * mm, name + code)
        c.line(SIDE_MARGIN, PAGE_H - 12 * mm, PAGE_W - SIDE_MARGIN, PAGE_H - 12 * mm)
    c.line(SIDE_MARGIN, 16 * mm, PAGE_W - SIDE_MARGIN, 16 * mm)
    c.setFont(REGULAR, FOOTER_SIZE)
    c.setFillColor(MUTED)
    c.drawString(SIDE_MARGIN, 12 * mm, 'This is a computer-generated payslip and does not require a signature.')
    c.drawString(SIDE_MARGIN, 8.5 * mm, _fit(c, furniture['footer_left'], REGULAR, FOOTER_SIZE, half_width + 20 * mm))
    c.drawRightString(PAGE_W - SIDE_MARGIN, 8.5 * mm, f'Page {page} of {total_pages}  ·  Powered by AIRA HRMS')
    c.setFont(SEMIBOLD, FOOTER_SIZE)
    c.setFillColor(SECONDARY)
    c.drawRightString(PAGE_W - SIDE_MARGIN, 12 * mm, 'Confidential – For Employee Use Only')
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
    settings_obj = PayrollSettings.objects.first()
    document = build_payslip_document(
        payslip, gratuity_rate=settings_obj.gratuity_rate if settings_obj else 0, ytd=ytd, date_format=details['date_format'],
    )
    story = [
        *header(details, document),
        *section_heading('Employee details'), detail_grid(document.employee_fields),
        *section_heading('Attendance summary'), detail_grid(document.attendance, shaded=True),
        *section_heading('Earnings and deductions'), earnings_and_deductions(document),
        net_salary(document),
        ytd_and_employer(document),
    ]
    queries = f'Payroll queries: {details["support_email"]}  ·  ' if details['support_email'] else ''
    furniture = {
        'running_left': '  ·  '.join(filter(None, [details['name'], f'Payslip {document.month_label}'])),
        'employee_name': document.employee_name,
        'employee_code': document.employee_code,
        'footer_left': f'{queries}Generated on {format_date(timezone.localdate(), details["date_format"])}',
    }
    buffer = BytesIO()
    # SimpleDocTemplate's frame adds 6 pt of padding inside the margins; taking it off the margins puts the content exactly 16 mm in,
    # level with the header and footer lines drawn on the canvas.
    frame_padding = 6
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=SIDE_MARGIN - frame_padding, rightMargin=SIDE_MARGIN - frame_padding,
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
    }


def payslip_pdf_file(payslip: EmployeePayslip) -> tuple[str, bytes]:
    """(filename, PDF bytes) for one payslip: what the employee downloads and what the dispatch email attaches."""
    return f'payslip-{payslip.cycle.cycle_start.strftime("%Y-%m")}.pdf', render_payslip_pdf(payslip, ytd=payslip_ytd(payslip))
