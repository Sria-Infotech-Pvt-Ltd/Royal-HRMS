import io
import logging
from decimal import Decimal, ROUND_HALF_UP

from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.responses import error
from core.permissions import has_perm as _has_perm
from apps.payroll.models import PayrollCycle, EmployeePayslip, PayrollSettings, BranchPayrollConfig
from apps.payroll.views.cycles import (
    _is_admin, component_gross, payslip_amount_payable, payslip_component_wise, payslip_day_breakdown,
    payslip_lop_deducted, payslip_salary_days,
)
from apps.branch.models import Branch

logger = logging.getLogger(__name__)

_ZERO = Decimal('0')
_PF_FALLBACK_CEILING = Decimal('15000.00')


def _round_int(value: Decimal) -> int:
    """Round a Decimal to the nearest integer using standard half-up rounding."""
    return int(value.quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _get_authorized_cycle(request, cycle_pk, resource_label: str = 'ECR file'):
    """
    Resolve + authorize a payroll cycle for a statutory export — the
    permission, existence, branch-scoping, and status checks shared by
    every such export (ECR Excel/PDF/text, and the ESIC Challan in
    esic.py, which imports this rather than duplicating it), extracted so
    they can't drift between formats or file types.

    resource_label customizes the permission/status error text only (e.g.
    'ESIC Challan') — every other check and message stays identical
    regardless of caller.

    Returns (cycle, None) on success, or (None, error_response) if access
    should be denied — same checks, same order, same messages the Excel
    download already used before this was extracted.
    """
    if not (_has_perm(request.user, 'payroll.view') or _has_perm(request.user, 'payroll.edit')):
        return None, error(f'You do not have permission to download the {resource_label}.', http_status=403)

    try:
        cycle = PayrollCycle.objects.select_related('branch').get(pk=cycle_pk)
    except PayrollCycle.DoesNotExist:
        return None, error('Payroll cycle not found.', http_status=404)

    # Branch-scoped access: a non-admin can only download for their own
    # branch. _is_admin (superuser or settings.edit) is the actual "global
    # admin" signal used everywhere else in payroll (see cycles.py) — a
    # payroll.view/edit holder who simply has no branch assigned is NOT
    # necessarily an admin, and the previous version of this check silently
    # let such a user through to every branch's cycle once user_branch_id
    # was None, since `user_branch_id and ...` short-circuited to False.
    # (User.branch is the branch *name*, so the user's own branch is resolved
    # via the payroll scope helper; company-wide cycles need all-branch access.)
    from apps.payroll.services_payroll_approval import cycle_in_scope
    if not cycle_in_scope(request.user, cycle):
        return None, error('You do not have access to this payroll cycle.', http_status=403)

    if cycle.status not in ('payslips_generated', 'query_window_open', 'paid', 'closed'):
        return None, error(
            f'{resource_label} is only available after payslips have been generated.',
            http_status=400,
        )

    return cycle, None


def _ecr_filename(cycle: PayrollCycle, extension: str) -> str:
    period = cycle.cycle_start.strftime('%b_%Y') if cycle.cycle_start else 'cycle'
    try:
        branch_name = cycle.branch.branch_name if cycle.branch_id else 'All'
    except Exception:
        branch_name = 'All'
    branch = branch_name.replace(' ', '_')
    return f'ECR_{period}_{branch}.{extension}'


def _resolve_pf_wage_base(ps: EmployeePayslip, branch_config_by_name: dict) -> Decimal:
    """
    The wage base PF was actually calculated on for this payslip. Prefers
    the value stored at processing time (pf_wage_base — exact, by
    construction). Payslips computed before that field existed fall back to
    recomputing from the employee's OWN branch config (not the unrelated
    company-wide PayrollSettings.edli_wage_ceiling this function used to
    read) — same basic_only / basic_plus_allowances rule, same ceiling,
    that apps/payroll/views/cycles.py._compute_employee_payslip applied.
    This is a best-effort reconstruction for legacy rows only; it's exactly
    why validate_ecr() (services_ecr_filing.py) recomputes independently
    and flags a mismatch rather than trusting this silently.
    """
    if ps.pf_wage_base is not None:
        return ps.pf_wage_base

    basic = ps.basic or _ZERO
    branch_config = branch_config_by_name.get(getattr(ps.employee, 'branch', None))
    if branch_config is None:
        return min(basic, _PF_FALLBACK_CEILING)

    if branch_config.pf_wage_basis == BranchPayrollConfig.PF_WAGE_BASIC_PLUS_ALLOWANCES:
        uncapped = basic + (ps.special_allowance or _ZERO) + _other_earnings_total(ps)
    else:
        uncapped = basic
    return min(uncapped, branch_config.pf_wage_ceiling)


def _other_earnings_total(ps: EmployeePayslip) -> Decimal:
    return sum((Decimal(str(v)) for v in (ps.other_earnings or {}).values()), _ZERO)


def _compute_ecr_rows(cycle: PayrollCycle, settings: PayrollSettings) -> list:
    """Return one dict per employee payslip, with all ECR columns computed."""
    eps_rate = settings.eps_rate / 100
    edli_wage_ceil = settings.edli_wage_ceiling
    rows = []

    payslips = list(
        EmployeePayslip.objects
        .filter(cycle=cycle)
        .select_related('employee', 'employee__profile')
        .order_by('employee__full_name')
    )

    # Only needed as a fallback for payslips predating pf_wage_base — see
    # _resolve_pf_wage_base's docstring.
    branch_names = {getattr(ps.employee, 'branch', None) for ps in payslips}
    branch_config_by_name = {
        b.branch_name: b.payroll_config
        for b in Branch.objects.filter(branch_name__in=branch_names).select_related('payroll_config')
        if hasattr(b, 'payroll_config')
    }

    for idx, ps in enumerate(payslips, start=1):
        emp     = ps.employee
        profile = getattr(emp, 'profile', None)

        basic        = ps.basic or _ZERO
        gross        = ps.gross_earnings or _ZERO
        pf_wage      = _resolve_pf_wage_base(ps, branch_config_by_name)
        epf_contrib  = ps.pf_employee or _ZERO                   # employee 12%
        eps_contrib  = (pf_wage * eps_rate).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        epf_diff     = max(_ZERO, epf_contrib - eps_contrib)
        ncp_days     = _round_int(ps.lop_days or _ZERO)

        rows.append({
            'sr_no':              idx,
            'employee_name':      emp.full_name or '',
            'uan':                (profile.uan_number        if profile else '') or '',
            'name_as_per_aadhar': (profile.name_as_per_aadhar if profile else '') or '',
            'gross_wages':        _round_int(gross),
            'basic_wages':        _round_int(basic),
            'pension_wages':      _round_int(pf_wage),
            'edli_wages':         _round_int(min(basic, edli_wage_ceil)),
            'epf_contribution':   _round_int(epf_contrib),
            'eps_contribution':   int(eps_contrib),
            'epf_eps_difference': _round_int(epf_diff),
            'ncp_days':           ncp_days,
            # Carried through for validate_ecr()'s reconciliation checks —
            # not part of the EPFO column layout, harmless extra dict key
            # for the xlsx/pdf/text builders below (they only read named keys).
            'pf_employer':        ps.pf_employer or _ZERO,
        })

    return rows


def _build_ecr_xlsx(cycle: PayrollCycle, rows: list) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'ECR'

    # ── Header ─────────────────────────────────────────────────────────────────
    header_fill   = PatternFill('solid', fgColor='1A3A6E')
    header_font   = Font(bold=True, color='FFFFFF', size=10)
    center_align  = Alignment(horizontal='center', vertical='center', wrap_text=True)
    thin          = Side(border_style='thin', color='CCCCCC')
    cell_border   = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = [
        'Sr No', 'Employee Name', 'UAN',
        'Employee Name as per Aadhar',
        'Gross Wages', 'Basic Wages', 'Pension Wages', 'EDLI Wages',
        'EPF Contribution', 'EPS Contribution', 'EPF and EPS Difference', 'NCP',
    ]
    col_widths = [6, 28, 14, 30, 12, 12, 12, 12, 14, 14, 20, 6]

    ws.row_dimensions[1].height = 36
    for col, (title, width) in enumerate(zip(headers, col_widths), start=1):
        cell = ws.cell(row=1, column=col, value=title)
        cell.font      = header_font
        cell.fill      = header_fill
        cell.alignment = center_align
        cell.border    = cell_border
        ws.column_dimensions[cell.column_letter].width = width

    # ── Data rows ──────────────────────────────────────────────────────────────
    num_font    = Font(size=10)
    num_align   = Alignment(horizontal='right', vertical='center')
    text_align  = Alignment(horizontal='left',  vertical='center')

    totals = {k: 0 for k in [
        'gross_wages', 'basic_wages', 'pension_wages', 'edli_wages',
        'epf_contribution', 'eps_contribution', 'epf_eps_difference', 'ncp_days',
    ]}

    for row_idx, row in enumerate(rows, start=2):
        values = [
            row['sr_no'], row['employee_name'], row['uan'],
            row['name_as_per_aadhar'],
            row['gross_wages'], row['basic_wages'], row['pension_wages'], row['edli_wages'],
            row['epf_contribution'], row['eps_contribution'], row['epf_eps_difference'], row['ncp_days'],
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.border    = cell_border
            cell.font      = num_font
            cell.alignment = num_align if isinstance(value, (int, float, Decimal)) else text_align

        for key in totals:
            totals[key] += row[key]

    # ── Totals row ─────────────────────────────────────────────────────────────
    total_row = len(rows) + 2
    total_fill = PatternFill('solid', fgColor='FFF9C4')
    total_font = Font(bold=True, size=10)

    total_values = [
        '', 'TOTAL', '', '',
        totals['gross_wages'], totals['basic_wages'], totals['pension_wages'], totals['edli_wages'],
        totals['epf_contribution'], totals['eps_contribution'], totals['epf_eps_difference'], totals['ncp_days'],
    ]
    for col, value in enumerate(total_values, start=1):
        cell = ws.cell(row=total_row, column=col, value=value)
        cell.font      = total_font
        cell.fill      = total_fill
        cell.border    = cell_border
        cell.alignment = num_align if isinstance(value, (int, float)) else text_align

    ws.freeze_panes = 'A2'

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _build_ecr_pdf(cycle: PayrollCycle, rows: list) -> bytes:
    """Same ECR columns/totals as _build_ecr_xlsx above, laid out as a PDF table."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    period_label = cycle.cycle_start.strftime('%B %Y') if cycle.cycle_start else ''
    try:
        branch_label = cycle.branch.branch_name if cycle.branch_id else 'All Branches'
    except Exception:
        branch_label = 'All Branches'

    headers = [
        'Sr No', 'Employee Name', 'UAN', 'Employee Name\nas per Aadhar',
        'Gross\nWages', 'Basic\nWages', 'Pension\nWages', 'EDLI\nWages',
        'EPF\nContribution', 'EPS\nContribution', 'EPF-EPS\nDifference', 'NCP',
    ]
    table_data = [headers]

    totals = {k: 0 for k in [
        'gross_wages', 'basic_wages', 'pension_wages', 'edli_wages',
        'epf_contribution', 'eps_contribution', 'epf_eps_difference', 'ncp_days',
    ]}
    for row in rows:
        table_data.append([
            row['sr_no'], row['employee_name'], row['uan'], row['name_as_per_aadhar'],
            row['gross_wages'], row['basic_wages'], row['pension_wages'], row['edli_wages'],
            row['epf_contribution'], row['eps_contribution'], row['epf_eps_difference'], row['ncp_days'],
        ])
        for key in totals:
            totals[key] += row[key]

    table_data.append([
        '', 'TOTAL', '', '',
        totals['gross_wages'], totals['basic_wages'], totals['pension_wages'], totals['edli_wages'],
        totals['epf_contribution'], totals['eps_contribution'], totals['epf_eps_difference'], totals['ncp_days'],
    ])

    table = Table(table_data, repeatRows=1)
    last_row = len(table_data) - 1
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1A3A6E')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, last_row), (-1, last_row), 'Helvetica-Bold'),
        ('BACKGROUND', (0, last_row), (-1, last_row), colors.HexColor('#FFF9C4')),
        ('FONTSIZE', (0, 0), (-1, -1), 7.5),
        ('ALIGN', (4, 0), (-1, -1), 'RIGHT'),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CCCCCC')),
        ('ROWBACKGROUNDS', (0, 1), (-1, last_row - 1), [colors.white, colors.HexColor('#F7F9FC')]),
    ]))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4),
        leftMargin=12 * mm, rightMargin=12 * mm, topMargin=14 * mm, bottomMargin=12 * mm,
    )
    doc.build([
        Paragraph(f'ECR (Electronic Challan-cum-Return) — {period_label}', styles['Heading2']),
        Paragraph(f'Branch: {branch_label}', styles['Normal']),
        Spacer(1, 10),
        table,
    ])
    return buf.getvalue()


def _build_ecr_text(rows: list) -> str:
    """
    EPFO Unified Portal ECR text file — one '#~#'-delimited line per employee,
    in the field order the portal's ECR upload expects: UAN, Member Name,
    Gross Wages, EPF Wages, EPS Wages, EDLI Wages, EPF Contribution Remitted,
    EPS Contribution Remitted, EPF-EPS Difference Remitted, NCP Days, Refund
    of Advances. This is the publicly documented field layout; EPFO has
    revised the exact spec before (this codebase's own ECR history — see
    migration comments — already shows drift caused by manual DB patches
    elsewhere), so validate the very first real upload against the current
    Unified Portal spec before relying on it for a live filing.
    """
    lines = []
    for row in rows:
        # EPFO's Unified Portal expects the name exactly as registered against
        # the UAN (Aadhaar-linked KYC) — unlike the xlsx/pdf exports (which
        # show employee_name and name_as_per_aadhar as two separate columns
        # for HR's own cross-checking), the actual upload file must use the
        # Aadhaar name; a mismatch against full_name (nicknames, casing,
        # middle-name differences) is a real cause of portal upload rejection.
        # Falls back to employee_name only when name_as_per_aadhar was never
        # captured, so the row isn't left blank.
        member_name = row['name_as_per_aadhar'] or row['employee_name']
        lines.append('#~#'.join(str(v) for v in [
            row['uan'],
            member_name,
            row['gross_wages'],
            row['basic_wages'],
            row['pension_wages'],
            row['edli_wages'],
            row['epf_contribution'],
            row['eps_contribution'],
            row['epf_eps_difference'],
            row['ncp_days'],
            0,  # Refund of Advances — not tracked in this system; always 0
        ]) + '#~#')
    return '\r\n'.join(lines)


class CycleECRDownloadView(APIView):
    """GET /payroll/cycles/<pk>/ecr/  — download ECR Excel for a payroll cycle."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        cycle, err = _get_authorized_cycle(request, cycle_pk)
        if err:
            return err

        settings_obj = PayrollSettings.objects.first()
        if settings_obj is None:
            settings_obj = PayrollSettings()

        rows = _compute_ecr_rows(cycle, settings_obj)
        if not rows:
            return error('No payslips found for this cycle.', http_status=404)

        try:
            xlsx_bytes = _build_ecr_xlsx(cycle, rows)
        except Exception as exc:
            logger.error('ECR xlsx generation failed for cycle %s: %s', cycle_pk, exc)
            return error('Failed to generate ECR file. Please try again.', http_status=500)

        filename = _ecr_filename(cycle, 'xlsx')
        response = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        logger.info('ECR downloaded for cycle %s by %s', cycle_pk, request.user.email)
        return response


class CycleECRPdfDownloadView(APIView):
    """GET /payroll/cycles/<pk>/ecr/pdf/  — download ECR as PDF for a payroll cycle."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        cycle, err = _get_authorized_cycle(request, cycle_pk)
        if err:
            return err

        settings_obj = PayrollSettings.objects.first()
        if settings_obj is None:
            settings_obj = PayrollSettings()

        rows = _compute_ecr_rows(cycle, settings_obj)
        if not rows:
            return error('No payslips found for this cycle.', http_status=404)

        try:
            pdf_bytes = _build_ecr_pdf(cycle, rows)
        except Exception as exc:
            logger.error('ECR pdf generation failed for cycle %s: %s', cycle_pk, exc)
            return error('Failed to generate ECR PDF file. Please try again.', http_status=500)

        filename = _ecr_filename(cycle, 'pdf')
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        logger.info('ECR PDF downloaded for cycle %s by %s', cycle_pk, request.user.email)
        return response


class CycleECRTextDownloadView(APIView):
    """GET /payroll/cycles/<pk>/ecr-text/ — EPFO Unified Portal ECR upload text file."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        cycle, err = _get_authorized_cycle(request, cycle_pk)
        if err:
            return err

        settings_obj = PayrollSettings.objects.first() or PayrollSettings()
        rows = _compute_ecr_rows(cycle, settings_obj)
        if not rows:
            return error('No payslips found for this cycle.', http_status=404)

        missing_uan = [r['employee_name'] for r in rows if not r['uan']]
        if missing_uan:
            return error(
                'The following employees have no UAN on file — add it before filing: '
                + ', '.join(missing_uan)
            )

        text = _build_ecr_text(rows)
        filename = _ecr_filename(cycle, 'txt')

        response = HttpResponse(text, content_type='text/plain')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        logger.info('ECR text file downloaded for cycle %s by %s', cycle_pk, request.user.email)
        return response


# ─── Payroll register (Excel) ────────────────────────────────────────────────
# The saved payslips of one cycle, as they are: nothing is recalculated or
# changed. No bank, UAN or ESIC numbers. Same access rule as the ECR export.

_FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


def _register_text(cell, value) -> None:
    """Text cell that Excel never evaluates (formula-injection safe)."""
    text = '' if value is None else str(value)
    cell.value = text
    cell.data_type = 's'


def _dec(value) -> Decimal:
    try:
        return Decimal(str(value)) if value not in (None, '') else _ZERO
    except Exception:
        return _ZERO


def _ordered_keys(payslips, attr) -> list:
    """Component names in first-seen order across the cycle (dynamic columns)."""
    seen = []
    for p in payslips:
        for name in (getattr(p, attr) or {}):
            if name not in seen:
                seen.append(name)
    return seen


_LOP_SOURCE_LABELS = {'attendance': 'Attendance', 'manual': 'Manual (payroll days)', 'import': 'Imported (payroll days)'}


def _earned_names(payslips) -> list:
    seen = []
    for p in payslips:
        for row in (p.earned_components or []):
            if row.get('name') not in seen:
                seen.append(row.get('name'))
    return seen


def _earned(p, name):
    for row in (p.earned_components or []):
        if row.get('name') == name:
            return _dec(row.get('earned'))
    return None if not p.earned_components else _ZERO


def _days_basis_label(p) -> str:
    """Salary Days Basis as computed, with the non-payable weekdays when any (e.g. "Calendar days excl. Sunday")."""
    label = _DAYS_BASIS_LABELS.get(payslip_salary_days(p)[0], '')
    excluded = (p.identity_snapshot or {}).get('salary_excluded_weekdays') or []
    return f"{label} excl. {', '.join(d.title() for d in excluded)}" if label and excluded else label


def register_columns(payslips) -> list:
    """(group, header, kind, getter) for every column; kind: text / days / money."""
    def ident(key):
        # Details saved with the payslip (an empty saved value stays empty). Older
        # payslips have none: the branch of a branch run is the run's branch;
        # everything else is the employee's current value, flagged in its own column.
        def get(p):
            snap = p.identity_snapshot or {}
            if key in snap:
                return snap[key]
            if key == 'branch' and p.cycle.branch_id:
                return p.cycle.branch.branch_name
            return getattr(p.employee, {'employee_name': 'full_name', 'employee_code': 'employee_id'}.get(key, key), '')
        return get

    earn = _ordered_keys(payslips, 'other_earnings')
    ded = _ordered_keys(payslips, 'other_deductions')
    cols = [
        ('Employee', 'Employee ID', 'text', ident('employee_code')),
        ('Employee', 'Employee Name', 'text', ident('employee_name')),
        ('Employee', 'Branch', 'text', ident('branch')),
        ('Employee', 'Department', 'text', ident('department')),
        ('Employee', 'Designation', 'text', ident('designation')),
        ('Employee', 'Employee Details Source', 'text', lambda p: 'As at payroll' if p.identity_snapshot
         else 'Current (not recorded at payroll time)'),
        ('Attendance', 'Working Days', 'days', lambda p: Decimal(p.total_working_days or 0)),
        ('Attendance', 'LOP Days', 'days', lambda p: _dec(p.lop_days)),
        # Under the saved Salary Days Basis (calendar / 30 / working days), less days
        # outside employment and LOP — see payslip_day_breakdown.
        ('Attendance', 'Paid Days', 'days', lambda p: Decimal(payslip_day_breakdown(p)['paid_days'])),
        # The LOP divisor saved with the payslip (Salary Days Basis when computed).
        ('Attendance', 'Salary Days Basis', 'text', _days_basis_label),
        ('Attendance', 'Salary Days (LOP divisor)', 'days', lambda p: Decimal(payslip_salary_days(p)[1] or 0)),
        ('Attendance', 'LOP Deducted', 'text', lambda p: 'Yes' if payslip_lop_deducted(p) else 'No (branch setting)'),
        ('Attendance', 'Not Employed Days', 'days', lambda p: Decimal(payslip_day_breakdown(p)['not_employed_days'])),
        ('Attendance', 'Eligible Days', 'days', lambda p: Decimal(payslip_day_breakdown(p)['eligible_days'])),
        ('Attendance', 'LOP Source', 'text', lambda p: _LOP_SOURCE_LABELS.get(
            (p.identity_snapshot or {}).get('lop_source') or 'attendance', '')),
        ('Attendance', 'Salary Proration', 'text', lambda p: 'Component-wise earned' if payslip_component_wise(p)
         else 'Gross-based LOP'),
        ('Salary', 'Annual CTC', 'money', lambda p: _dec(p.annual_ctc)),
        ('Salary', 'Monthly CTC', 'money', lambda p: _dec(p.monthly_ctc)),
        ('Earnings', 'Basic', 'money', lambda p: _dec(p.basic)),
        ('Earnings', 'HRA', 'money', lambda p: _dec(p.hra)),
        ('Earnings', 'Special Allowance', 'money', lambda p: _dec(p.special_allowance)),
    ]
    cols += [('Earnings', name, 'money', (lambda n: lambda p: _dec((p.other_earnings or {}).get(n)))(name))
             for name in earn]
    # Earned for the pay days, per component (saved at processing; blank on older payslips).
    earned_names = _earned_names(payslips)
    cols += [('Earned (for pay days)', name, 'money', (lambda n: lambda p: _earned(p, n))(name)) for name in earned_names]
    if earned_names:
        cols.append(('Earned (for pay days)', 'Earned Gross', 'money',
                     lambda p: None if p.earned_gross is None else _dec(p.earned_gross)))
    cols += [
        ('Earnings', 'Bonus', 'money', lambda p: _dec(p.bonus)),
        ('Earnings', 'Reimbursements', 'money', lambda p: _dec(p.reimbursements)),
        ('Earnings', 'Additions / Arrears', 'money', lambda p: _dec(p.adjustments_earning)),
        ('Earnings', 'Gross Earnings', 'money', lambda p: _dec(p.gross_earnings)),
        ('Earnings', 'Monthly Gross (components)', 'money', lambda p: _dec(p.monthly_gross) if p.monthly_gross is not None
         else _dec(component_gross(p))),
        ('Employee Deductions', 'LOP Deduction', 'money', lambda p: _dec(p.lop_deduction)),
        ('Employee Deductions', 'PF (Employee)', 'money', lambda p: _dec(p.pf_employee)),
        ('Employee Deductions', 'ESI (Employee)', 'money', lambda p: _dec(p.esi_employee)),
        ('Employee Deductions', 'Professional Tax', 'money', lambda p: _dec(p.pt_deduction)),
        ('Employee Deductions', 'LWF (Employee)', 'money', lambda p: _dec(p.lwf_employee)),
    ]
    cols += [('Employee Deductions', name, 'money', (lambda n: lambda p: _dec((p.other_deductions or {}).get(n)))(name))
             for name in ded]
    cols += [
        ('Employee Deductions', 'Other Deductions (Adjustments)', 'money', lambda p: _dec(p.adjustments_deduction)),
        ('Employee Deductions', 'Total Deductions', 'money', lambda p: _dec(p.total_deductions)),
        ('Net', 'Net Payable', 'money', lambda p: _dec(p.net_pay)),
        # Performance Allowance withheld from / released into Final Payable, and the balance after.
        ('Net', 'PA Withheld', 'money', lambda p: _dec(p.pa_withheld)),
        ('Net', 'PA Released', 'money', lambda p: _dec(p.pa_released)),
        ('Net', 'PA Outstanding', 'money',
         lambda p: _dec((p.identity_snapshot or {}).get('pa_outstanding_after'))),
        # Amount paid (bank transfer): Final Payable; Net Pay on payslips from before it existed.
        ('Net', 'Final Payable', 'money', lambda p: _dec(payslip_amount_payable(p))),
        ('Employer Contributions (not deducted)', 'PF (Employer)', 'money', lambda p: _dec(p.pf_employer)),
        ('Employer Contributions (not deducted)', 'ESI (Employer)', 'money', lambda p: _dec(p.esi_employer)),
        ('Employer Contributions (not deducted)', 'LWF (Employer)', 'money', lambda p: _dec(p.lwf_employer)),
        ('Employer Contributions (not deducted)', 'Total Employer Contribution', 'money',
         lambda p: _dec(p.pf_employer) + _dec(p.esi_employer) + _dec(p.lwf_employer)),
        ('Employer Contributions (not deducted)', 'Total PF (Employee + Employer)', 'money',
         lambda p: _dec(p.pf_employee) + _dec(p.pf_employer)),
        ('CTC', 'Configured Monthly CTC', 'money', lambda p: _dec(p.monthly_ctc)),
        ('CTC', 'Earned CTC', 'money', lambda p: None if p.earned_ctc is None else _dec(p.earned_ctc)),
        ('Status', 'Payslip Status', 'text', lambda p: p.get_status_display()),
    ]
    return cols


def _register_branch_label(cycle) -> str:
    return cycle.branch.branch_name if cycle.branch_id else 'All branches (company-wide cycle)'


def register_filename(cycle) -> str:
    import re
    branch = cycle.branch.branch_name if cycle.branch_id else 'All_Branches'
    branch = re.sub(r'[^A-Za-z0-9]+', '_', branch).strip('_') or 'Branch'
    return f'Payroll_Register_{branch}_{cycle.cycle_start:%d%b%Y}_to_{cycle.cycle_end:%d%b%Y}.xlsx'


def build_register_xlsx(cycle, payslips, *, generated_by: str = '') -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from django.utils import timezone
    from apps.payroll.views.cycles import _company_header
    from apps.payroll.models import cycle_reference

    cols = register_columns(payslips)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Payroll Register'
    last = len(cols) + 1                                   # + S.No column
    bold = Font(bold=True)
    thin = Side(style='thin', color='BFBFBF')
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill('solid', fgColor='1E4E8C')
    group_fill = PatternFill('solid', fgColor='DCE6F2')
    total_fill = PatternFill('solid', fgColor='FFF2CC')
    money_fmt, days_fmt = '#,##0.00', '0.0'

    company = (_company_header() or {}).get('company_name') or ''
    final = cycle.status != PayrollCycle.STATUS_PAYSLIPS_GENERATED
    status = cycle.get_status_display()
    if cycle.status == PayrollCycle.STATUS_QUERY_WINDOW_OPEN:
        status = 'Published (employee query window open)'
    info = [
        ('Company', company),
        ('Report', 'Payroll Register'),
        ('Branch', _register_branch_label(cycle)),
        ('Payroll cycle', cycle_reference(cycle)),
        ('Payroll period', f'{cycle.cycle_start:%d %b %Y} to {cycle.cycle_end:%d %b %Y} (pay date {cycle.pay_date:%d %b %Y})'),
        ('Payroll status', status if final else f'{status} - NOT FINAL: amounts may change after Recompute'),
        ('Generated', f"{timezone.localtime():%d %b %Y %H:%M}" + (f' by {generated_by}' if generated_by else '')),
        ('Employees', str(len(payslips))),
    ]
    legacy = sum(1 for p in payslips if not p.identity_snapshot)
    if legacy:
        info.append(('Note', f'{legacy} payslip(s) were generated before employee details were saved with payslips: '
                             'their department and designation (and branch, for a company-wide run) are the '
                             "employee's current details - see 'Employee Details Source'."))
    for i, (label, value) in enumerate(info, start=1):
        ws.cell(row=i, column=1, value=label).font = bold
        cell = ws.cell(row=i, column=2)
        _register_text(cell, value)
        ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=min(last, 10))
        if (label == 'Payroll status' and not final) or label == 'Note':
            cell.font = Font(bold=True, color='C00000')
    ws.cell(row=1, column=2).font = Font(bold=True, size=14)

    group_row, head_row = len(info) + 2, len(info) + 3
    # Group headings (merged over their columns) and column headings.
    groups = [('', 1)]
    for g, *_ in cols:
        if groups[-1][0] == g:
            groups[-1] = (g, groups[-1][1] + 1)
        else:
            groups.append((g, 1))
    col = 1
    for g, span in groups:
        c = ws.cell(row=group_row, column=col, value=g or None)
        c.font, c.fill, c.alignment = bold, group_fill, Alignment(horizontal='center')
        if span > 1:
            ws.merge_cells(start_row=group_row, start_column=col, end_row=group_row, end_column=col + span - 1)
        col += span
    headers = ['S.No'] + [h for _, h, _, _ in cols]
    for idx, h in enumerate(headers, start=1):
        c = ws.cell(row=head_row, column=idx)
        _register_text(c, h)
        c.font = Font(bold=True, color='FFFFFF')
        c.fill, c.border = head_fill, box
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    ws.row_dimensions[head_row].height = 32

    totals = [_ZERO] * len(cols)
    row = head_row
    for n, p in enumerate(payslips, start=1):
        row += 1
        ws.cell(row=row, column=1, value=n).border = box
        for i, (_, _, kind, get) in enumerate(cols):
            c = ws.cell(row=row, column=i + 2)
            c.border = box
            value = get(p)
            if kind == 'text':
                _register_text(c, value)
            elif value is None:
                c.value = None                  # not saved on this (older) payslip — blank, not 0
            else:
                totals[i] += value
                c.value = float(value)
                c.number_format = money_fmt if kind == 'money' else days_fmt

    row += 1
    ws.cell(row=row, column=1, value='Grand Total').font = bold
    for i in range(last):
        c = ws.cell(row=row, column=i + 1)
        c.fill, c.border = total_fill, box
    for i, (_, _, kind, _) in enumerate(cols):
        if kind == 'money':
            c = ws.cell(row=row, column=i + 2, value=float(totals[i]))
            c.number_format, c.font = money_fmt, bold

    widths = [7] + [max(12, min(34, len(h) + 4)) for h in headers[1:]]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w
    ws.column_dimensions['B'].width = max(ws.column_dimensions['B'].width, 16)
    ws.column_dimensions['C'].width = 28
    ws.freeze_panes = ws.cell(row=head_row + 1, column=4)        # headings + S.No / ID / name stay visible
    if payslips:
        ws.auto_filter.ref = f'A{head_row}:{get_column_letter(last)}{head_row + len(payslips)}'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class CyclePayrollRegisterDownloadView(APIView):
    """GET /payroll/cycles/<pk>/register/ — every saved payslip of the cycle as
    one Excel sheet (read-only; same access rule as the ECR export)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        cycle, err = _get_authorized_cycle(request, cycle_pk, resource_label='Payroll register')
        if err:
            return err
        payslips = list(EmployeePayslip.objects.filter(cycle=cycle).select_related('employee', 'cycle__branch')
                        .order_by('employee__employee_id', 'employee__full_name'))
        if not payslips:
            return error('No payslips found for this cycle.', http_status=404)
        try:
            data = build_register_xlsx(cycle, payslips, generated_by=request.user.full_name or '')
        except Exception:
            logger.error('Payroll register generation failed for cycle %s', cycle_pk, exc_info=True)
            return error('Failed to generate the payroll register. Please try again.', http_status=500)
        from apps.accounts.models import AuditLog
        from core.responses import get_client_ip
        AuditLog.objects.create(
            user=request.user, action='payroll_register_downloaded', module='payroll', object_id=str(cycle.pk),
            changes={'cycle_start': cycle.cycle_start.isoformat(), 'cycle_end': cycle.cycle_end.isoformat(),
                     'status': cycle.status, 'payslip_count': len(payslips)},
            branch=cycle.branch.branch_name if cycle.branch_id else '', ip_address=get_client_ip(request),
        )
        filename = register_filename(cycle)
        response = HttpResponse(
            data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


_DAYS_BASIS_LABELS = dict(BranchPayrollConfig.SALARY_DAYS_BASIS_CHOICES)



# ── Payslip PDF (stored on Dispatch; Standard and Wage slip layouts) ─────────
# Server-side rendering of the two on-screen layouts (components/payroll/
# PayslipDocument.tsx and WageSlipDocument.tsx, lib/payslipLayout.ts), from the
# SAVED payslip as EmployeePayslipSerializer returns it — nothing is recalculated.
# Bank details are not printed (the stored PDF is a document employees keep).

_PS_PRIMARY, _PS_PRIMARY_C = '#1e4e8c', '#5b86c9'
_PS_SUCCESS, _PS_SUCCESS_C = '#1b8a6b', '#d8f3dc'
_PS_ERROR, _PS_ERROR_C = '#c0392b', '#ffdad6'
_PS_INFO, _PS_INFO_C = '#0e7c86', '#e6f1fb'
_PS_OUTLINE, _PS_OUTLINE_V, _PS_VARIANT, _PS_BG_LOW = '#7c8aa3', '#d3dae8', '#4f5d75', '#eff2f8'
_PS_FONT = None


def _ps_fonts() -> tuple:
    """(regular, bold, rupee prefix). A TTF with the ₹ sign when the server has one."""
    global _PS_FONT
    if _PS_FONT is None:
        import os
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        candidates = [
            ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
            ('C:/Windows/Fonts/segoeui.ttf', 'C:/Windows/Fonts/segoeuib.ttf'),
            ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/arialbd.ttf'),
        ]
        _PS_FONT = ('Helvetica', 'Helvetica-Bold', 'Rs. ')
        for reg, bold in candidates:
            if os.path.exists(reg) and os.path.exists(bold):
                try:
                    pdfmetrics.registerFont(TTFont('PayslipSans', reg))
                    pdfmetrics.registerFont(TTFont('PayslipSans-Bold', bold))
                    _PS_FONT = ('PayslipSans', 'PayslipSans-Bold', '\u20b9')
                    break
                except Exception:
                    continue
    return _PS_FONT


def _num(v) -> float:
    try:
        n = float(v if v not in (None, '') else 0)
    except (TypeError, ValueError):
        return 0.0
    return n if n == n else 0.0


def _round(x: float) -> int:                       # JavaScript Math.round
    import math
    return int(math.floor(x + 0.5))


def _indian(n: float, decimals: int = 0) -> str:
    neg = n < 0
    n = abs(n)
    if decimals:
        whole = int(n)
        frac = round(n - whole, decimals)
        if frac >= 1:
            whole, frac = whole + 1, 0
        frac_s = (f'{frac:.{decimals}f}'[1:]).rstrip('0').rstrip('.')
    else:
        whole, frac_s = _round(n), ''
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ','.join(parts + [tail])
    return ('-' if neg else '') + s + frac_s


def _inr(n) -> str:
    return _ps_fonts()[2] + _indian(_num(n))


def _component_rows(slip) -> list:
    rows = [('Basic', _num(slip.get('basic'))), ('HRA', _num(slip.get('hra'))),
            ('Special Allowance', _num(slip.get('special_allowance')))]
    rows += [(k, _num(v)) for k, v in (slip.get('other_earnings') or {}).items()]
    return [r for i, r in enumerate(rows) if i == 0 or r[1] != 0]


_EARNED_ROLE_LABELS = {'basic': 'Basic', 'hra': 'HRA', 'special_allowance': 'Special Allowance'}


def _earned_rows(slip):
    """Component-wise earned salary: [(label, monthly, earned)] as saved with the payslip;
    None for the gross-based LOP deduction or payslips from before earned amounts were saved."""
    rows = slip.get('earned_components') or []
    if slip.get('proration_method') != 'component_earned' or not rows:
        return None
    return [(_EARNED_ROLE_LABELS.get(r.get('role'), r.get('name', '')), _num(r.get('monthly')), _num(r.get('earned')))
            for r in rows]


def _split_lop(actuals: list, lop: float) -> list:
    total = sum(actuals)
    if total <= 0:
        return [0 for _ in actuals]
    target = max(0, _round(total - max(0, lop)))
    factor = target / total
    earned = [_round(a * factor) for a in actuals]
    diff = target - sum(earned)
    if diff:
        largest = max(range(len(actuals)), key=lambda i: (actuals[i], -i))
        earned[largest] += diff
    return earned


def _adjustment_rows(slip, kind: str) -> list:
    items = [i for i in (slip.get('adjustment_items') or [])
             if (i.get('type') == 'deduction') == (kind == 'deduction')]
    if items:
        return [(i.get('label', ''), _num(i.get('amount'))) for i in items]
    total = _num(slip.get('adjustments_deduction' if kind == 'deduction' else 'adjustments_earning'))
    return [('Other deductions' if kind == 'deduction' else 'Additions', total)] if total else []


def _additions_outside_gross(slip) -> bool:
    additions = _num(slip.get('adjustments_earning'))
    if not additions:
        return False
    saved = _earned_rows(slip)
    components = sum(e for _, _, e in saved) if saved else sum(a for _, a in _component_rows(slip))
    inside = components + _num(slip.get('bonus')) + _num(slip.get('reimbursements')) + additions
    return abs(_num(slip.get('gross_earnings')) - inside) > 0.5


def _hidden(slip) -> frozenset:
    """Payslip components switched off for this payslip (serializer payslip_hidden)."""
    return frozenset(slip.get('payslip_hidden') or ())


def _drop_zero_rows(rows: list, hidden: frozenset, keys: dict) -> list:
    """Deduction rows (label, amount) without the switched-off ones whose amount is 0;
    a non-zero amount is always kept, so the payslip still adds up."""
    return [r for r in rows if not (keys.get(r[0]) in hidden and not _num(r[1]))]


def _wage_slip_model(slip) -> dict:
    saved = _earned_rows(slip)
    if saved:      # component-wise earned salary: the saved amounts, unrounded
        components = [(label, monthly) for label, monthly, _ in saved]
        earnings = [(label, monthly, earned) for label, monthly, earned in saved]
    else:
        components = _component_rows(slip)
        earned = _split_lop([a for _, a in components], _num(slip.get('lop_deduction')))
        earnings = [(label, _round(a), earned[i]) for i, (label, a) in enumerate(components)]
    if _num(slip.get('bonus')):
        earnings.append(('Bonus', None, _num(slip.get('bonus'))))
    if _num(slip.get('reimbursements')):
        earnings.append(('Reimbursement', None, _num(slip.get('reimbursements'))))
    earnings += [(label, None, amount) for label, amount in _adjustment_rows(slip, 'earning')]
    deductions = [('PF', _num(slip.get('pf_employee'))), ('PT', _num(slip.get('pt_deduction'))),
                  ('ESIC', _num(slip.get('esi_employee'))), ('LWF', _num(slip.get('lwf_employee')))]
    deductions += [(k, _num(v)) for k, v in (slip.get('other_deductions') or {}).items()]
    deductions += _adjustment_rows(slip, 'deduction')
    present = {d[0].lower() for d in deductions}
    for label in slip.get('fixed_deduction_rows') or []:
        if label.lower() not in present:
            deductions.append((label, 0.0))
            present.add(label.lower())
    return {'earnings': earnings, 'deductions': deductions, 'totals': {
        'actual': round(sum(a for _, a in components), 2) if saved else _round(sum(a for _, a in components)),
        'earned': round(sum(e[2] for e in earnings), 2),
        'deductions': _num(slip.get('total_deductions')) - _num(slip.get('lop_deduction')),
        'net': _num(slip.get('net_pay'))}}


def _pa_lines(slip) -> list:
    """[(label, amount)] for Performance Allowance withheld / released and the Final
    Payable — only when the payslip withheld or released any (otherwise Net Pay is paid)."""
    withheld, released = _num(slip.get('pa_withheld')), _num(slip.get('pa_released'))
    if not withheld and not released:
        return []
    lines = []
    if withheld:
        lines.append(('Less: Performance Allowance withheld', -withheld))
    if released:
        lines.append(('Add: Performance Allowance released', released))
    lines.append(('FINAL PAYABLE', _num(slip.get('amount_payable'))))
    return lines


def _wage_slip_title(cycle_start: str, cycle_end: str) -> str:
    import calendar
    import datetime
    s, e = datetime.date.fromisoformat(cycle_start), datetime.date.fromisoformat(cycle_end)
    if s.day == 1 and (s.year, s.month) == (e.year, e.month) and e.day == calendar.monthrange(e.year, e.month)[1]:
        return f'WAGES SLIP FOR THE MONTH OF {s:%B}-{s.year}'.upper()
    fmt = lambda d: f'{d.day} {d:%b}-{d:%y}'.upper()
    return f'WAGES SLIP FOR THE PERIOD {fmt(s)} TO {fmt(e)}'


def _fmt_date(iso) -> str:
    import datetime
    if not iso:
        return ''
    return datetime.date.fromisoformat(str(iso)[:10]).strftime('%d %b %Y')


def _fmt_month(iso) -> str:
    import datetime
    return datetime.date.fromisoformat(str(iso)[:10]).strftime('%B %Y')


def _file_bytes(field_file):
    """Bytes of a stored image (logo / stamp), or None — never fails the PDF."""
    if not field_file:
        return None
    try:
        with field_file.storage.open(field_file.name, 'rb') as fh:
            return fh.read()
    except Exception:
        logger.warning('Payslip PDF: could not read %s', getattr(field_file, 'name', ''))
        return None


def _image(data: bytes, max_w: float, max_h: float):
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image
    try:
        reader = ImageReader(io.BytesIO(data))
        w, h = reader.getSize()
        scale = min(max_w / w, max_h / h, 1)
        return Image(io.BytesIO(data), width=w * scale, height=h * scale)
    except Exception:
        return None


def _standard_story(slip, header, company):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    reg, bold, _ = _ps_fonts()
    C = colors.HexColor

    def P(text, size=9, color='#1b1f2a', font=None, align=0, leading=None):
        from xml.sax.saxutils import escape
        return Paragraph(escape(str(text)), ParagraphStyle('p', fontName=font or reg, fontSize=size, textColor=C(color),
                                                           alignment=align, leading=leading or size * 1.3))

    W = 182 * mm
    story = []
    address = ', '.join(x for x in [header.get('address'), header.get('city'), header.get('state'),
                                    header.get('pin_code')] if x)
    hidden = _hidden(slip)
    left = []
    logo = (_image(_file_bytes(getattr(company, 'logo', None)), 45 * mm, 14 * mm)
            if company and 'logo' not in hidden else None)
    if logo:
        left.append(logo)
    left.append(P(header.get('company_name') or '—', 13, '#ffffff', bold))
    if 'company_address' not in hidden:
        left.append(P(address, 8, '#dbe4f3'))
    if header.get('cin') and 'cin' not in hidden:
        left.append(P(f"CIN: {header['cin']}", 7.5, '#c7d4ea'))
    right = [P('PAYSLIP', 18, '#ffffff', bold, 2), P(_fmt_month(slip['cycle_start']), 9, '#dbe4f3', align=2),
             P(f"Salary Date: {_fmt_date(slip.get('pay_date'))}", 8, '#c7d4ea', align=2)]
    head = Table([[left, right]], colWidths=[W * 0.62, W * 0.38])
    head.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), C(_PS_PRIMARY)), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                              ('LEFTPADDING', (0, 0), (-1, -1), 14), ('RIGHTPADDING', (0, 0), (-1, -1), 14),
                              ('TOPPADDING', (0, 0), (-1, -1), 12), ('BOTTOMPADDING', (0, 0), (-1, -1), 12)]))
    story.append(head)

    strip = [('Employee', slip.get('employee_name') or '—'), ('Employee ID', slip.get('employee_id_code') or '—')]
    if 'department' not in hidden:
        strip.append(('Department', slip.get('department') or '—'))
    if 'branch' not in hidden:
        strip.append(('Branch', slip.get('branch') or '—'))
    if slip.get('designation') and 'designation' not in hidden:
        strip.append(('Designation', slip['designation']))
    if slip.get('uan_display'):
        strip.append(('UAN', slip['uan_display']))
    if slip.get('esic_display'):
        strip.append(('ESIC No.', slip['esic_display']))
    cells = [[P(label.upper(), 6.5, _PS_OUTLINE), P(value, 8.5, '#1b1f2a', bold)] for label, value in strip]
    rows = [cells[i:i + 4] + [''] * (4 - len(cells[i:i + 4])) for i in range(0, len(cells), 4)]
    st = Table(rows, colWidths=[W / 4] * 4)
    st.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), C(_PS_BG_LOW)), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                            ('LINEAFTER', (0, 0), (-2, -1), 0.5, C(_PS_OUTLINE_V)),
                            ('LINEBELOW', (0, -1), (-1, -1), 0.5, C(_PS_OUTLINE_V)),
                            ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
    story += [st, Spacer(1, 5 * mm)]

    lop_days = _num(slip.get('lop_days'))
    lop_amt = _num(slip.get('lop_deduction'))
    basis = slip.get('salary_days_basis')
    excluded = slip.get('salary_excluded_weekdays') or []
    lop_basis = (f"{slip.get('salary_days')} days (calendar days excl. {', '.join(d.title() for d in excluded)})"
                 if basis == 'calendar_days' and excluded
                 else f"{slip.get('salary_days')} calendar days" if basis == 'calendar_days'
                 else '30 days' if basis == 'fixed_30'
                 else f"{slip.get('salary_days')} scheduled days" if basis == 'scheduled_days' else '')
    saved = _earned_rows(slip)
    if lop_days > 0:
        lop_sub = ('recorded, not deducted' if slip.get('lop_deduction_enabled') is False
                   else 'earned salary for the days paid' if saved
                   else f'{_inr(lop_amt)} deducted' + (f' · per day = monthly salary ÷ {lop_basis}' if lop_basis else ''))
    else:
        lop_sub = 'no LOP'
    working = _num(slip.get('total_working_days'))
    fmt_days = lambda d: _indian(d, 1) if d % 1 else str(int(d))
    att = [(fmt_days(working), 'Working Days', _fmt_month(slip['cycle_start']), '#1b1f2a'),
           (fmt_days(_num((slip.get('day_breakdown') or {}).get('paid_days', working - lop_days))),
            'Paid Days', 'days credited', _PS_SUCCESS),
           (fmt_days(lop_days if lop_days > 0 else 0), 'Loss of Pay', lop_sub,
            _PS_ERROR if lop_days > 0 else _PS_OUTLINE)]
    at = Table([[[P(v, 15, c, bold, 1), P(l, 7.5, _PS_VARIANT, align=1), P(s, 6.5, _PS_OUTLINE, align=1)]
                 for v, l, s, c in att]], colWidths=[W / 3] * 3)
    at.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.5, C(_PS_OUTLINE_V)),
                            ('LINEAFTER', (0, 0), (-2, -1), 0.5, C(_PS_OUTLINE_V)),
                            ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
    if 'attendance' not in hidden:
        story += [at, Spacer(1, 5 * mm)]

    additions = _adjustment_rows(slip, 'earning')
    separate = _additions_outside_gross(slip)
    if saved:      # component-wise earned salary: each component as earned for the pay days
        names = {'Basic': 'Basic Salary', 'HRA': 'House Rent Allowance (HRA)'}
        earn = [(names.get(label, label), earned) for label, _, earned in saved] + [('Bonus', slip.get('bonus'))]
    else:
        earn = [('Basic Salary', slip.get('basic')), ('House Rent Allowance (HRA)', slip.get('hra')),
                ('Special Allowance', slip.get('special_allowance')), ('Bonus', slip.get('bonus'))]
        earn += list((slip.get('other_earnings') or {}).items())
    if not separate:
        earn += additions
    ded = [('Provident Fund (PF)', slip.get('pf_employee')), ('ESI', slip.get('esi_employee')),
           ('Professional Tax (PT)', slip.get('pt_deduction')), ('Labour Welfare Fund', slip.get('lwf_employee'))]
    ded += list((slip.get('other_deductions') or {}).items())
    ded += _adjustment_rows(slip, 'deduction')
    ded.append(('Loss of Pay (LOP)', slip.get('lop_deduction')))
    earn = [(l, _num(v)) for l, v in earn if _num(v) != 0]
    ded = [(l, _num(v)) for l, v in ded if _num(v) != 0]
    n = max(len(earn), len(ded), 1)
    half = W / 2
    data = [[P('EARNINGS', 7.5, _PS_SUCCESS, bold), '', P('DEDUCTIONS', 7.5, _PS_ERROR, bold), '']]
    for i in range(n):
        e = earn[i] if i < len(earn) else None
        d = ded[i] if i < len(ded) else None
        data.append([P(e[0], 8.5, _PS_VARIANT) if e else '', P(_inr(e[1]), 8.5, '#1b1f2a', bold, 2) if e else '',
                     P(d[0], 8.5, _PS_VARIANT) if d else '', P(_inr(d[1]), 8.5, _PS_ERROR, bold, 2) if d else ''])
    data.append([P('Gross Earnings', 9, _PS_SUCCESS, bold), P(_inr(slip.get('gross_earnings')), 10, _PS_SUCCESS, bold, 2),
                 P('Total Deductions', 9, _PS_ERROR, bold), P(_inr(slip.get('total_deductions')), 10, _PS_ERROR, bold, 2)])
    ed = Table(data, colWidths=[half * 0.62, half * 0.38, half * 0.62, half * 0.38])
    last = len(data) - 1
    ed.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (1, 0), C(_PS_SUCCESS_C)), ('BACKGROUND', (2, 0), (3, 0), C(_PS_ERROR_C)),
        ('BACKGROUND', (0, last), (1, last), C(_PS_SUCCESS_C)), ('BACKGROUND', (2, last), (3, last), C(_PS_ERROR_C)),
        ('LINEBELOW', (0, 1), (-1, last - 1), 0.4, C(_PS_OUTLINE_V)), ('BOX', (0, 0), (-1, -1), 0.5, C(_PS_OUTLINE_V)),
        ('LINEAFTER', (1, 0), (1, -1), 0.5, C(_PS_OUTLINE_V)), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5)]))
    story += [ed, Spacer(1, 5 * mm)]

    add_total = sum(a for _, a in additions)
    if separate and add_total > 0:
        rows = [[P('ADDITIONS', 7.5, _PS_SUCCESS, bold), P(_inr(add_total), 9, _PS_SUCCESS, bold, 2)]]
        rows += [[P(l, 8.5, _PS_VARIANT), P(_inr(a), 8.5, '#1b1f2a', bold, 2)] for l, a in additions if a]
        t = Table(rows, colWidths=[W * 0.7, W * 0.3])
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), C(_PS_SUCCESS_C)),
                               ('BOX', (0, 0), (-1, -1), 0.5, C(_PS_SUCCESS_C))]))
        story += [t, Spacer(1, 5 * mm)]
    reimb = _num(slip.get('reimbursements'))
    if reimb > 0:
        t = Table([[P('REIMBURSEMENTS', 7.5, _PS_INFO, bold), P(_inr(reimb), 9, _PS_INFO, bold, 2)]],
                  colWidths=[W * 0.7, W * 0.3])
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), C(_PS_INFO_C))]))
        story += [t, Spacer(1, 5 * mm)]

    paid = slip.get('status') == 'paid' and slip.get('paid_at')
    formula = f"Gross {_inr(slip.get('gross_earnings'))} − Ded. {_inr(slip.get('total_deductions'))}"
    if separate and add_total > 0:
        formula += f' + Add. {_inr(add_total)}'
    if reimb > 0:
        formula += f' + Reimb. {_inr(reimb)}'
    sub = f"Paid on {_fmt_date(slip.get('paid_at'))}" if paid else f"Salary date {_fmt_date(slip.get('pay_date'))}"
    net = Table([[[P('Net Salary Paid' if paid else 'Net Salary', 9.5, '#e6f4ef', bold), P(sub, 7.5, '#d7efe6'),
                   P(formula, 7.5, '#d7efe6')],
                  [P(_inr(slip.get('net_pay')), 20, '#ffffff', bold, 2), P('In Hand', 7.5, '#d7efe6', align=2)]]],
                colWidths=[W * 0.6, W * 0.4])
    net.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), C(_PS_SUCCESS)), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                             ('LEFTPADDING', (0, 0), (-1, -1), 14), ('RIGHTPADDING', (0, 0), (-1, -1), 14),
                             ('TOPPADDING', (0, 0), (-1, -1), 10), ('BOTTOMPADDING', (0, 0), (-1, -1), 10)]))
    story += [net, Spacer(1, 5 * mm)]
    pa = _pa_lines(slip)
    if pa:                                               # Net Salary -> Final Payable (amount transferred)
        t = Table([[P('PERFORMANCE ALLOWANCE', 7.5, _PS_INFO, bold), '']]
                  + [[P(l, 8.5, _PS_VARIANT if i < len(pa) - 1 else '#1b1f2a', bold if i == len(pa) - 1 else None),
                      P(_inr(a), 8.5, '#1b1f2a', bold, 2)] for i, (l, a) in enumerate(pa)],
                  colWidths=[W * 0.7, W * 0.3])
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), C(_PS_INFO_C)), ('BOX', (0, 0), (-1, -1), 0.5, C(_PS_INFO_C))]))
        story += [t, Spacer(1, 5 * mm)]
    if 'footer_note' not in hidden:
        foot = 'This is a computer-generated payslip and does not require a signature.'
        phone = getattr(company, 'official_phone', '') if company else ''
        if phone:
            foot += f' For queries contact HR at {phone}.'
        story.append(P(foot, 7.5, _PS_OUTLINE, align=1))
    return story


def _wage_slip_story(slip, header, stamp_bytes):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    reg, bold, _ = _ps_fonts()
    C = colors.HexColor

    def P(text, size=8.5, font=None, align=0, color='#111111', markup=False):
        from xml.sax.saxutils import escape
        return Paragraph(str(text) if markup else escape(str(text)),
                         ParagraphStyle('w', fontName=font or reg, fontSize=size, alignment=align,
                                        textColor=C(color), leading=size * 1.3))

    W = 182 * mm
    amt = lambda n: _indian(_num(n), 2)
    story = []
    address = ', '.join(x for x in [header.get('address'), header.get('city'), header.get('state'),
                                    header.get('pin_code')] if x)
    hidden = _hidden(slip)
    head = []
    if slip.get('principal_employer_name') and 'principal_employer' not in hidden:
        head.append(P(slip['principal_employer_name'], 7.5, bold, 2))
    from xml.sax.saxutils import escape
    head.append(P(f"<u>{escape(header.get('company_name') or '—')}</u>", 14, bold, 1, '#c00000', markup=True))
    if address and 'company_address' not in hidden:
        head.append(P(address, 8, align=1))
    head.append(P(_wage_slip_title(slip['cycle_start'], slip['cycle_end']), 9, bold, 1))
    ht = Table([[head]], colWidths=[W])
    ht.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.8, C('#222222'))]))
    story.append(ht)

    lop_days = _num(slip.get('lop_days'))
    working = _num(slip.get('total_working_days'))
    fmt_days = lambda d: _indian(d, 1) if d % 1 else str(int(d))
    left = [('EMPLOYEE CODE', slip.get('employee_id_code') or '—'), ('EMPLOYEE NAME', slip.get('employee_name') or '—')]
    if 'department' not in hidden:
        left.append(('DEPARTMENT', slip.get('department') or '—'))
    if 'designation' not in hidden:
        left.append(('DESIGNATION', slip.get('designation') or '—'))
    right = []
    if slip.get('uan_display') is not None:
        right.append(('PF / UAN', slip.get('uan_display') or '—'))
    if slip.get('esic_display') is not None:
        right.append(('ESIC NO.', slip.get('esic_display') or '—'))
    if 'attendance' not in hidden:
        right += [('MONTH DAYS', fmt_days(working)), ('PRESENT', fmt_days(working - lop_days)),
                  ('LOP DAYS', fmt_days(lop_days))]
    rows = []
    for i in range(max(len(left), len(right))):
        l = left[i] if i < len(left) else ('', '')
        r = right[i] if i < len(right) else ('', '')
        rows.append([P(l[0], 8, bold), P(l[1]), P(r[0], 8, bold), P(r[1], align=2)])
    it = Table(rows, colWidths=[W * 0.22, W * 0.33, W * 0.22, W * 0.23])
    it.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.6, C('#222222')),
                            ('BACKGROUND', (0, 0), (0, -1), C('#fafafa')), ('BACKGROUND', (2, 0), (2, -1), C('#fafafa'))]))
    story.append(it)

    model = _wage_slip_model(slip)
    model['deductions'] = _drop_zero_rows(model['deductions'], hidden, _WAGE_ZERO_ROW_KEYS)
    n = max(len(model['earnings']), len(model['deductions']))
    grid = [[P('SALARY HEAD', 8, bold, 1), P('ACTUAL', 8, bold, 1), P('EARNING', 8, bold, 1),
             P('DEDUCTION', 8, bold, 1), '']]
    for i in range(n):
        e = model['earnings'][i] if i < len(model['earnings']) else None
        d = model['deductions'][i] if i < len(model['deductions']) else None
        grid.append([P(e[0]) if e else '', P(amt(e[1]), align=2) if e and e[1] is not None else '',
                     P(amt(e[2]), align=2) if e else '', P(d[0]) if d else '', P(amt(d[1]), align=2) if d else ''])
    t = model['totals']
    grid.append([P('TOTAL GROSS', 8.5, bold), P(amt(t['actual']), 8.5, bold, 2), P(amt(t['earned']), 8.5, bold, 2),
                 P('TOTAL DEDUCTION', 8.5, bold), P(amt(t['deductions']), 8.5, bold, 2)])
    grid.append([P('NET SALARY PAY', 8.5, bold), P(amt(t['net']), 8.5, bold, 2), '', '', ''])
    net_row = len(grid) - 1
    for label, value in _pa_lines(slip):                 # Net Pay -> Final Payable (PA withheld / released)
        grid.append([P(label, 8.5, bold), P(amt(value), 8.5, bold, 2), '', '', ''])
    gt = Table(grid, colWidths=[W * 0.25, W * 0.17, W * 0.17, W * 0.24, W * 0.17])
    spans = [s for r in range(net_row, len(grid)) for s in (('SPAN', (1, r), (2, r)), ('SPAN', (3, r), (4, r)))]
    gt.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.6, C('#222222')), ('BACKGROUND', (0, 0), (-1, 0), C('#b4c6e7')),
                            ('SPAN', (3, 0), (4, 0)), *spans]))
    story += [gt, Spacer(1, 8 * mm)]

    if 'signature_stamp' in hidden:
        return story
    stamp = _image(stamp_bytes, 60 * mm, 40 * mm) if stamp_bytes else None   # about the size of the Excel wage slip's stamp
    right_cell = ([stamp] if stamp else []) + [P('Authorized Signature', 8.5, align=2)]
    sign = Table([[P('Employee Signature', 8.5), right_cell]], colWidths=[W / 2, W / 2])
    sign.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'BOTTOM'), ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
                              ('TOPPADDING', (0, 0), (-1, -1), 18)]))
    story.append(sign)
    return story


# Rows each layout prints as 0 that a payslip component can switch off while 0.
_WAGE_ZERO_ROW_KEYS = {'PF': 'pf_row', 'PT': 'pt_row', 'ESIC': 'esi_row', 'LWF': 'lwf_row'}
_TABULAR_ZERO_ROW_KEYS = {'Provident Fund': 'pf_row', 'Professional Tax': 'pt_row', 'ESIC': 'esi_row', 'LWF': 'lwf_row',
                          'Advance': 'advance_row'}


_TABULAR_EARNING_LABELS = {'HRA': 'House Rent Allowance', 'Bonus': 'Bonus 8.33%'}


def _tabular_model(slip) -> dict:
    """Tabular layout: the wage slip's earned amounts and deductions, plus Performance
    Allowance released (earning) / withheld (deduction), so Net Pay is the amount paid
    (frontend: lib/payslipLayout tabularModel)."""
    wage = _wage_slip_model(slip)
    hidden = _hidden(slip)
    # (label, earned, actual): actual is the full-month amount; None for bonus / additions / PA released
    earnings = [(_TABULAR_EARNING_LABELS.get(label, label), earned, actual) for label, actual, earned in wage['earnings']]
    # Always an "Other Allowance" row (0 in both columns) after the salary components,
    # unless a component of that name is already listed (or the row is switched off).
    if 'other_allowance_row' not in hidden and not any('other allowance' in e[0].lower() for e in earnings):
        components_end = max((i + 1 for i, e in enumerate(earnings) if e[2] is not None), default=0)
        earnings.insert(components_end, ('Other Allowance', 0.0, 0))
    released, withheld = _num(slip.get('pa_released')), _num(slip.get('pa_withheld'))
    if released:
        earnings.append(('Performance Allowance (Released)', released, None))
    pf, pt, esic, lwf, *rest = wage['deductions']
    deductions = [('Professional Tax', pt[1]), ('Provident Fund', pf[1])]
    deductions.append(('ESIC', esic[1]))                 # always shown, 0 when not deducted
    deductions += [('LWF', lwf[1]), *rest]
    # Always an "Advance" row (0 when none) unless a deduction for an advance is already listed,
    # e.g. a "Salary Advance" adjustment.
    if not any('advance' in label.lower() for label, _ in deductions):
        deductions.append(('Advance', 0.0))
    deductions = _drop_zero_rows(deductions, hidden, _TABULAR_ZERO_ROW_KEYS)
    if withheld:
        deductions.append(('Performance Allowance (Withheld)', withheld))
    return {'earnings': earnings, 'deductions': deductions, 'totals': {
        'earnings': round(sum(e[1] for e in earnings), 2), 'deductions': round(sum(a for _, a in deductions), 2),
        'actual': wage['totals']['actual'], 'net': _num(slip.get('amount_payable'))}}


_ONES = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve',
         'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen']
_TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']


def _words_below_1000(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(f'{_ONES[n // 100]} Hundred')
        n %= 100
    if n >= 20:
        parts.append(_TENS[n // 10] + (f' {_ONES[n % 10]}' if n % 10 else ''))
    elif n:
        parts.append(_ONES[n])
    return ' '.join(parts)


def _indian_words(n: int) -> str:
    """Whole number in words, Indian grouping (Crore / Lakh / Thousand)."""
    parts = []
    for size, name in ((10 ** 7, 'Crore'), (10 ** 5, 'Lakh'), (1000, 'Thousand')):
        if n >= size:
            q = n // size
            parts.append(f'{_indian_words(q) if size == 10 ** 7 else _words_below_1000(q)} {name}')
            n %= size
    if n:
        parts.append(_words_below_1000(n))
    return ' '.join(parts)


def amount_in_words(amount) -> str:
    """Indian numbering: 14181 -> 'Rupees Fourteen Thousand One Hundred Eighty One Only';
    paise when present ('… and Fifty Paise Only'). Frontend: lib/payslipLayout amountInWords."""
    total = int(Decimal(str(_num(amount))).copy_abs().quantize(Decimal('0.01'), ROUND_HALF_UP) * 100)
    rupees, paise = divmod(total, 100)
    text = 'Rupees ' + (_indian_words(rupees) or 'Zero')
    if paise:
        text += f' and {_words_below_1000(paise)} Paise'
    return text + ' Only'


def _tabular_title(cycle_end: str) -> str:
    import datetime
    e = datetime.date.fromisoformat(str(cycle_end)[:10])     # salary month = cycle end
    return f'Payslip For the Month of {e:%b} - {e.year}'


def _tabular_story(slip, header, company):
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    reg, bold, _ = _ps_fonts()
    C = colors.HexColor
    YELLOW, LINE = C('#ffc000'), C('#555555')

    def P(text, size=8.5, font=None, align=0, markup=False):
        return Paragraph(str(text) if markup else escape(str(text)),
                         ParagraphStyle('t', fontName=font or reg, fontSize=size, alignment=align, leading=size * 1.3))

    def amt(n):
        return _indian(_num(n), 2)

    def amt2(n):
        whole, _, frac = _indian(_num(n), 2).partition('.')
        return f'{whole}.{frac.ljust(2, "0")}'

    W = 182 * mm
    story = []
    address = ', '.join(x for x in [header.get('address'), header.get('city'), header.get('state'),
                                    header.get('pin_code')] if x)
    hidden = _hidden(slip)
    logo = (_image(_file_bytes(getattr(company, 'logo', None)), 34 * mm, 34 * mm)
            if company and 'logo' not in hidden else None)
    # logo | name | empty column of the logo's width, so the name is centred on the page;
    # the name's size is reduced (13pt down to 9pt) to keep it on one line where it can.
    from reportlab.pdfbase.pdfmetrics import stringWidth
    name = header.get('company_name') or '—'
    name_w = W - 2 * 36 * mm - 16          # less the cell's left/right padding (6pt each)
    name_size = max(9.0, min(13.0, 13.0 * name_w / max(stringWidth(name, bold, 13), 1)))
    top = Table([[logo or '', P(name, name_size, bold, 1), '']], colWidths=[36 * mm, W - 72 * mm, 36 * mm])
    top.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    head = [[top]]
    if address and 'company_address' not in hidden:
        head.append([P(f'<u><font name="{bold}">Head Office:</font></u> {escape(address)}', 9, align=1, markup=True)])
    contact = slip.get('payslip_contact') or {}
    parts = []
    if contact.get('email'):
        parts.append(f"Email id- {escape(contact['email'])}")
    if contact.get('phone'):
        parts.append(f"Contact No- {escape(contact['phone'])}")
    if parts:
        head.append([P('&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;'.join(parts), 8.5, bold, 1, markup=True)])
    head.append([P(_tabular_title(slip['cycle_end']), 9.5, bold, 1)])
    ht = Table(head, colWidths=[W])
    ht.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.8, LINE), ('BACKGROUND', (0, -1), (-1, -1), YELLOW),
                            ('LINEABOVE', (0, -1), (-1, -1), 0.6, LINE)]))
    story.append(ht)

    working = _num(slip.get('total_working_days'))
    breakdown = slip.get('day_breakdown') or {}
    lop_days = _num(slip.get('lop_days'))
    worked = _num(breakdown['paid_days']) if breakdown.get('paid_days') is not None else max(0.0, working - lop_days)
    fmt_days = lambda d: _indian(d, 1) if d % 1 else str(int(d))
    left = [('Employee Id', slip.get('employee_id_code') or '—', None),
            ('Designation', slip.get('designation') or '—', 'designation'),
            ('Date Of Joining', _fmt_dmy(slip.get('date_of_joining')), 'date_of_joining'),
            ('PAN', slip.get('pan_number') or '—', 'pan'), ('Department', slip.get('department') or '—', 'department')]
    # UAN / ESIC as set in Payslip settings (masked / full), account number masked; '—' when not available.
    right = [('Location', slip.get('branch') or '—', 'branch'), ('LOP Days', fmt_days(lop_days), 'attendance'),
             ('Worked Days', fmt_days(worked), 'attendance'), ('UAN', slip.get('uan_display') or '—', 'uan'),
             ('ESIC No.', slip.get('esic_display') or '—', 'esic_number'),
             ('Bank Name', slip.get('bank_name') or '—', 'bank_account'),
             ('Account No.', slip.get('account_number_display') or '—', 'bank_account')]
    left = [(label, value) for label, value, key in left if key not in hidden]
    right = [(label, value) for label, value, key in right if key not in hidden]
    rows = [[P('Employee Name :', 8.5, bold), P(slip.get('employee_name') or '—', 8.5, bold), '', '']]
    for i in range(max(len(left), len(right))):
        l = left[i] if i < len(left) else ('', '')
        r = right[i] if i < len(right) else ('', '')
        rows.append([P(l[0]), P(l[1]), P(r[0]), P(r[1], align=1)])
    it = Table(rows, colWidths=[W * 0.24, W * 0.33, W * 0.17, W * 0.26])
    it.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.4, LINE), ('SPAN', (1, 0), (3, 0)),
                            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    story += [it, Spacer(1, 4 * mm)]

    model = _tabular_model(slip)
    n = max(len(model['earnings']), len(model['deductions']))
    grid = [[P('Salary Head', 9, bold), P('Actual (Rs)', 8.5, bold, 2), P('Amount (Rs)', 8.5, bold, 2),
             P('Deductions', 9, bold), P('Amount (Rs)', 8.5, bold, 2)]]
    for i in range(n):
        e = model['earnings'][i] if i < len(model['earnings']) else None
        d = model['deductions'][i] if i < len(model['deductions']) else None
        grid.append([P(e[0]) if e else '', P(amt(e[2]), align=2) if e and e[2] is not None else '',
                     P(amt(e[1]), align=2) if e else '',
                     P(d[0]) if d else '', P(amt(d[1]), align=2) if d else ''])
    t = model['totals']
    grid.append([P('Total Earnings', 9, bold), P(amt2(t['actual']), 9, bold, 2), P(amt2(t['earnings']), 9, bold, 2),
                 P('Total Deductions', 9, bold), P(amt2(t['deductions']), 9, bold, 2)])
    gt = Table(grid, colWidths=[W * 0.26, W * 0.14, W * 0.14, W * 0.32, W * 0.14])
    gt.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.8, LINE), ('BACKGROUND', (0, 0), (-1, 0), YELLOW),
                            ('LINEBELOW', (0, 0), (-1, 0), 0.6, LINE), ('LINEABOVE', (0, -1), (-1, -1), 0.8, LINE),
                            ('LINEAFTER', (2, 0), (2, -1), 0.6, LINE), ('LINEAFTER', (0, 0), (0, -1), 0.3, LINE),
                            ('LINEAFTER', (1, 0), (1, -1), 0.3, LINE), ('LINEAFTER', (3, 0), (3, -1), 0.3, LINE),
                            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    story.append(gt)

    foot = [[P('Net Pay:', 9, bold), P(amt2(t['net']), 9, bold)]]
    if 'net_pay_words' not in hidden:
        foot.append([P('Net Pay (In Words):', 9, bold), P(amount_in_words(t['net']), 9, bold)])
    if 'mode_of_payment' not in hidden:
        foot.append([P('Mode Of Payment:', 9, bold), P('Bank Transfer', 9, bold)])
    foot.append([P('Total Net Payable:', 9, bold), P(amt2(t['net']), 9, bold)])
    note = 'footer_note' not in hidden
    if note:
        foot.append([P('This is system generated payslip and does not require authentication', 8.5, bold), ''])
    ft = Table(foot, colWidths=[W * 0.24, W * 0.76])
    ft.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.8, LINE), ('LINEBELOW', (0, 0), (-1, -2), 0.4, LINE),
                            *([('SPAN', (0, -1), (1, -1))] if note else [])]))
    story.append(ft)
    return story


def _fmt_dmy(iso) -> str:
    import datetime
    if not iso:
        return '—'
    return datetime.date.fromisoformat(str(iso)[:10]).strftime('%d-%m-%y')


def build_payslip_pdf(payslip) -> bytes:
    """PDF bytes of a saved payslip in its layout (Standard / Wage slip / Tabular)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate
    from apps.accounts.models import Company
    from apps.payroll.serializers import EmployeePayslipSerializer
    slip = EmployeePayslipSerializer(payslip).data
    company = Company.objects.first()
    header = slip.get('company_header') or {
        'company_name': getattr(company, 'company_name', ''), 'address': getattr(company, 'address', ''),
        'city': getattr(company, 'city', ''), 'state': getattr(company, 'state', ''),
        'pin_code': getattr(company, 'pin_code', ''), 'cin': getattr(company, 'cin', '')}
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=12 * mm, title=f"Payslip {slip.get('employee_id_code') or ''} "
                                                         f"{_fmt_month(slip['cycle_start'])}",
                            author=header.get('company_name') or '')
    if slip.get('payslip_template') == 'wage_slip':
        settings_obj = PayrollSettings.objects.first()
        story = _wage_slip_story(slip, header, _file_bytes(getattr(settings_obj, 'payslip_stamp', None)))
    elif slip.get('payslip_template') == 'tabular':
        story = _tabular_story(slip, header, company)
    else:
        story = _standard_story(slip, header, company)
    doc.build(story)
    return buf.getvalue()


def payslip_pdf_filename(payslip) -> str:
    import re
    code = re.sub(r'[^A-Za-z0-9]+', '_', payslip.employee.employee_id or 'employee').strip('_') or 'employee'
    return f'Payslip_{code}_{payslip.cycle.cycle_start:%b%Y}.pdf'


def ensure_payslip_pdf(payslip) -> bytes:
    """The stored PDF, created (and stored in private storage) when missing."""
    from django.core.files.base import ContentFile
    if payslip.payslip_pdf:
        try:
            with payslip.payslip_pdf.storage.open(payslip.payslip_pdf.name, 'rb') as fh:
                return fh.read()
        except Exception:
            logger.warning('Stored payslip PDF unreadable for %s; rebuilding', payslip.pk)
    data = build_payslip_pdf(payslip)
    payslip.payslip_pdf.save(f'payslip_{payslip.pk}.pdf', ContentFile(data), save=False)
    EmployeePayslip.objects.filter(pk=payslip.pk).update(payslip_pdf=payslip.payslip_pdf.name)
    return data


class PayslipPdfView(APIView):
    """GET /payroll/payslips/<id>/pdf/ — the payslip PDF. The employee: their own, once
    dispatched (payroll.view_own). HR / Branch Admin: payslips of cycles in their payroll
    scope (payroll.view). Same access rules as the payslip detail."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        from apps.payroll.services_payroll_approval import cycle_in_scope
        payslip = (EmployeePayslip.objects.select_related('employee', 'cycle', 'cycle__branch')
                   .filter(pk=pk).first())
        if payslip is None:
            return error('Payslip not found.', http_status=404)
        is_own = payslip.employee_id == request.user.id
        if not _has_perm(request.user, 'payroll.view'):
            if not is_own or not _has_perm(request.user, 'payroll.view_own') \
                    or payslip.status == EmployeePayslip.STATUS_DRAFT:
                return error('Payslip not found.', http_status=404)
        if not is_own and not cycle_in_scope(request.user, payslip.cycle):
            return error('Payslip not found.', http_status=404)
        try:
            data = ensure_payslip_pdf(payslip) if payslip.status != EmployeePayslip.STATUS_DRAFT \
                else build_payslip_pdf(payslip)              # a draft is previewed, never stored
        except Exception:
            logger.exception('Payslip PDF failed for %s', payslip.pk)
            return error('The payslip PDF could not be generated. Please try again later.', http_status=500)
        resp = HttpResponse(data, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="{payslip_pdf_filename(payslip)}"'
        resp['Cache-Control'] = 'private, no-store'
        return resp
