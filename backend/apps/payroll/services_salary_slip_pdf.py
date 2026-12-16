"""
The salary slip PDF for new-engine slips: company branding (logo + name, "Powered by AIRA"), the employee's work details,
earnings and deductions side by side, totals, net pay and net pay in words. No bank, identity or contact details are printed.
A shadow slip (made beside live payroll, never paid) carries a "SHADOW - NOT FOR PAYMENT" mark on every page.
Same palette as the payslip PDF, so both look like one family (the colours live here so the two can be restyled separately).
"""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas

from apps.accounts.models import Company
from apps.payroll.services_pdf_branding import draw_company_logo, draw_company_title

PAGE_W, PAGE_H = A4
MARGIN = 16 * mm
COLUMN_W = (PAGE_W - 2 * MARGIN - 8 * mm) / 2

NAVY_DARK = colors.HexColor('#141B3C')
LAVENDER = colors.HexColor('#EEF0FB')
INK = colors.HexColor('#1A1A2E')
GREY = colors.HexColor('#767A94')
LINE = colors.HexColor('#E3E5F2')
NET_PAY_BAND = colors.HexColor('#241E52')


def _inr(amount) -> str:
    return f'{Decimal(amount or 0):,.2f}'


def _header(c, slip, company) -> float:
    c.setFillColor(NAVY_DARK)
    c.rect(0, PAGE_H - 40 * mm, PAGE_W, 40 * mm, fill=1, stroke=0)
    left = MARGIN + draw_company_logo(c, company, MARGIN, PAGE_H - 10 * mm)
    c.setFillColor(LAVENDER)
    draw_company_title(c, (company.company_name if company else '') or 'Company', left, PAGE_H - 18 * mm, PAGE_W - MARGIN - 60 * mm)
    c.setFont('Helvetica', 8)
    c.drawString(left, PAGE_H - 24 * mm, 'POWERED BY AIRA')
    c.setFont('Helvetica-Bold', 12)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 18 * mm, 'SALARY SLIP')
    c.setFont('Helvetica', 9)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 24 * mm, f'{slip.period_start:%d %b %Y} to {slip.period_end:%d %b %Y}')
    return PAGE_H - 48 * mm


def _details(c, slip, y) -> float:
    employee = slip.employee
    pairs = [('Employee', f'{employee.full_name} ({employee.employee_id})'), ('Designation', employee.designation or '-'),
             ('Department', employee.department or '-'), ('Branch', employee.branch or '-'),
             ('Working days', f'{slip.total_working_days.normalize():f}'), ('Payment days', f'{slip.payment_days.normalize():f}'),
             ('Leave without pay', f'{slip.leave_without_pay.normalize():f}'), ('Structure', slip.structure.code)]
    for index, (label, value) in enumerate(pairs):
        x = MARGIN + (index % 2) * (COLUMN_W + 8 * mm)
        row_y = y - (index // 2) * 6 * mm
        c.setFont('Helvetica', 8)
        c.setFillColor(GREY)
        c.drawString(x, row_y, label.upper())
        c.setFont('Helvetica-Bold', 9.5)
        c.setFillColor(INK)
        c.drawString(x + 32 * mm, row_y, str(value)[:48])
    return y - 4 * 6 * mm - 4 * mm


def _column(c, title, lines, x, y) -> float:
    c.setFillColor(LAVENDER)
    c.rect(x, y - 2 * mm, COLUMN_W, 7 * mm, fill=1, stroke=0)
    c.setFillColor(INK)
    c.setFont('Helvetica-Bold', 9)
    c.drawString(x + 3 * mm, y, title)
    c.drawRightString(x + COLUMN_W - 3 * mm, y, 'AMOUNT (INR)')
    y -= 8 * mm
    for line in lines:
        c.setFont('Helvetica', 9)
        c.setFillColor(GREY if line.is_statistical else INK)
        c.drawString(x + 3 * mm, y, (line.label + (' (info only)' if line.is_statistical else ''))[:44])
        c.drawRightString(x + COLUMN_W - 3 * mm, y, _inr(line.amount))
        c.setStrokeColor(LINE)
        c.line(x, y - 2 * mm, x + COLUMN_W, y - 2 * mm)
        y -= 6.5 * mm
    return y


def _totals(c, slip, y) -> None:
    c.setFont('Helvetica-Bold', 9.5)
    c.setFillColor(INK)
    c.drawString(MARGIN + 3 * mm, y, 'Gross pay')
    c.drawRightString(MARGIN + COLUMN_W - 3 * mm, y, _inr(slip.gross_pay))
    c.drawString(MARGIN + COLUMN_W + 11 * mm, y, 'Total deductions')
    c.drawRightString(PAGE_W - MARGIN - 3 * mm, y, _inr(slip.total_deduction))
    y -= 14 * mm
    c.setFillColor(NET_PAY_BAND)
    c.roundRect(MARGIN, y - 6 * mm, PAGE_W - 2 * MARGIN, 16 * mm, 3 * mm, fill=1, stroke=0)
    c.setFillColor(LAVENDER)
    c.setFont('Helvetica-Bold', 11)
    c.drawString(MARGIN + 5 * mm, y + 3 * mm, 'NET PAY')
    c.drawRightString(PAGE_W - MARGIN - 5 * mm, y + 3 * mm, _inr(slip.rounded_total))
    c.setFont('Helvetica', 8.5)
    c.drawString(MARGIN + 5 * mm, y - 2.5 * mm, slip.net_pay_in_words[:110])


def _shadow_mark(c) -> None:
    c.saveState()
    c.setFillColorRGB(0.85, 0.2, 0.2, alpha=0.12)
    c.setFont('Helvetica-Bold', 40)
    c.translate(PAGE_W / 2, PAGE_H / 2)
    c.rotate(30)
    c.drawCentredString(0, 0, 'SHADOW - NOT FOR PAYMENT')
    c.restoreState()


def render_salary_slip_pdf(slip) -> bytes:
    buffer = BytesIO()
    c = pdfcanvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f'Salary slip {slip.employee.employee_id} {slip.period_start:%b %Y}')
    if slip.is_shadow:
        _shadow_mark(c)
    y = _details(c, slip, _header(c, slip, Company.objects.first()))
    lines = list(slip.lines.all())
    earnings = [line for line in lines if line.group == 'earning']
    deductions = [line for line in lines if line.group == 'deduction']
    bottom = min(_column(c, 'EARNINGS', earnings, MARGIN, y), _column(c, 'DEDUCTIONS', deductions, MARGIN + COLUMN_W + 8 * mm, y))
    _totals(c, slip, bottom - 4 * mm)
    c.setFont('Helvetica', 7.5)
    c.setFillColor(GREY)
    c.drawCentredString(PAGE_W / 2, 12 * mm, 'This is a computer-generated salary slip. Powered by AIRA.')
    c.showPage()
    c.save()
    return buffer.getvalue()
