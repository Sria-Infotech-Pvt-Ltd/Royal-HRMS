import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import models as django_models
from django.shortcuts import get_object_or_404
from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from core.employee_order import employee_id_order
from core.permissions import HasCompletedOnboardingStatus

from core.responses import success, error, get_client_ip
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from apps.accounts.models import AuditLog
from apps.branch.models import Branch
from apps.payroll.models import (
    PayrollCycle,
    EmployeePayslip,
    PayrollSettings,
)
from apps.payroll.serializers import EmployeePayslipSerializer
from apps.payroll.services_committee import in_branch_scope, on_payslip_edited
from apps.payroll.services_cycle_lock import FINISHED_STATUSES
from apps.payroll.services_payslip_dispatch import DispatchRefused, dispatch_payslips
from apps.payroll.services_payslip_email import NOT_DISPATCHED, cycle_email_report, payslip_emails_enabled
from apps.payroll.views.shared import _is_admin
from apps.payroll.views.employee_salary import _resolve_employee

from apps.payroll.services_payroll_validation import cycle_calculation_issues
from apps.payroll.services_salary_timeline import salary_starts_after
from apps.payroll.services_payslip_totals import cycle_totals, recompute_totals

logger = logging.getLogger(__name__)


def _resolve_user_branch(user):
    """Return the Branch object for a non-org-wide user's assigned branch, or None."""
    if not user.branch:
        return None
    return Branch.objects.filter(branch_name=user.branch, status=Branch.STATUS_ACTIVE).first()


class EmployeePayslipHistoryView(APIView):
    """All payslips for a specific employee across every cycle (HR view) —
    powers the Payroll tab on the Employee Profile page. Mirrors
    EmployeeSalaryHistoryView's identifier resolution and branch scoping."""

    permission_classes = [IsAuthenticated]

    def get(self, request, employee_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view payslips.', http_status=403)

        employee = _resolve_employee(employee_pk)
        if not employee:
            return error('Employee not found.', http_status=404)
        if not _is_admin(request.user) and employee.branch != request.user.branch:
            return error('Access denied.', http_status=403)

        payslips = EmployeePayslip.objects.filter(
            employee=employee,
        ).select_related('cycle', 'salary_structure').order_by('-cycle__cycle_start')
        # An unreleased draft of a month before their salary starts is not a payslip they will get (dispatch refuses it).
        # Released payslips always stay listed, whatever the salary dates say now.
        salary_starts_on = salary_starts_after([employee.pk], date.min).get(employee.pk)
        if salary_starts_on:
            payslips = payslips.exclude(status=EmployeePayslip.STATUS_DRAFT, cycle__cycle_end__lt=salary_starts_on)

        page_obj, paginator = paginate(payslips, request)
        serializer = EmployeePayslipSerializer(page_obj.object_list, many=True)
        return success(
            'Payslips retrieved.',
            paginated_data(paginator, page_obj, serializer.data),
        )


class CyclePayslipListView(APIView):
    """List all payslips in a cycle (HR view)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view all payslips.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        # Same branch scoping as every other payroll list (cycles.py) — a
        # non-org-wide user (e.g. Branch Admin, who has payroll.view but not
        # settings.edit) could otherwise list every branch's payslips just by
        # knowing/guessing a cycle id from another branch.
        if not _has_perm(request.user, 'settings.edit'):
            branch_obj = _resolve_user_branch(request.user)
            if branch_obj is None or cycle.branch_id != branch_obj.id:
                return error('Payroll cycle not found.', http_status=404)
        payslips = cycle.payslips.select_related('employee').order_by(*employee_id_order('employee'))

        page_obj, paginator = paginate(payslips, request)
        page = list(page_obj.object_list)
        rows = EmployeePayslipSerializer(page, many=True).data
        # Whether each email went out: dispatch emails the payslips after marking them sent, so their status cannot say.
        # The counts cover the whole cycle, for the step's banner; the rows cover this page.
        email_statuses, email_summary = cycle_email_report(cycle)
        for row, payslip in zip(rows, page):
            row.update(email_statuses.get(payslip.pk, NOT_DISPATCHED))
        data = paginated_data(paginator, page_obj, rows)
        data['email_summary'] = email_summary
        # Whether dispatch emails the payslips right now (PAYSLIP_EMAIL_ENABLED): the step words its confirmation and offers
        # "Resend emails" accordingly.
        data['payslip_emails_enabled'] = payslip_emails_enabled()
        # Totals of the whole cycle (not this page), for the Earnings & Deductions summary cards.
        data['totals'] = cycle_totals(cycle)
        return success('Payslips retrieved.', data)


class CycleCalculationIssuesView(APIView):
    """GET the backend validation of a calculated cycle (services_payroll_validation): blocking errors and warnings over
    every payslip, for the Validation step. Dispatch applies the same check."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only payroll administrators can view payroll validation.', http_status=403)
        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        if not _is_admin(request.user):
            branch_obj = _resolve_user_branch(request.user)
            if branch_obj is None or cycle.branch_id != branch_obj.id:
                return error('Payroll cycle not found.', http_status=404)
        return success('Payroll validation retrieved.', cycle_calculation_issues(cycle))


class PayslipDetailView(APIView):
    """Get a single payslip. Employee can only see their own."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        payslip = get_object_or_404(EmployeePayslip.objects.select_related('employee', 'cycle'), pk=pk)

        is_own = payslip.employee_id == request.user.id
        if not _has_perm(request.user, 'payroll.view') and not is_own:
            return error('You can only view your own payslips.', http_status=403)
        # PAY-005: payroll.view alone must not open every employee's pay. Someone else's payslip is only visible inside
        # the viewer's scope (their branch, or their direct reports for a manager); settings.edit admins stay unrestricted.
        # Out of scope is reported as not found, like the cycle payslip list does for another branch's cycle.
        if not is_own:
            from apps.accounts.views.shared import _employee_out_of_scope_strict
            if _employee_out_of_scope_strict(request.user, payslip.employee):
                return error('Payslip not found.', http_status=404)

        return success('Payslip retrieved.', EmployeePayslipSerializer(payslip).data)


def _apply_expense_ids(payslip, expense_ids):
    """Link expense records to a payslip and return their total amount."""
    from apps.hrms.models import Expense
    # Unlink any expenses previously linked to this payslip
    Expense.objects.filter(disbursed_in_payslip=payslip).update(disbursed_in_payslip=None)
    if not expense_ids:
        return 0
    # Only accept approved expenses belonging to this employee that are currently undisbursed
    rows = list(Expense.objects.filter(
        id__in=expense_ids,
        employee=payslip.employee,
        status='approved',
        disbursed_in_payslip__isnull=True,
    ).values_list('id', 'amount'))
    if not rows:
        return 0
    valid_ids = [r[0] for r in rows]
    total = sum(r[1] for r in rows)
    Expense.objects.filter(id__in=valid_ids).update(disbursed_in_payslip=payslip)
    return total


def _sets_loss_of_pay(data) -> bool:
    """A request to enter loss of pay. Payroll does not depend on attendance (services_payroll_method), so LOP is always zero;
    0 is still accepted, which clears a loss of pay left on a draft payslip from before that change."""
    if 'lop_days' not in data:
        return False
    try:
        return Decimal(str(data['lop_days'])) != 0
    except (InvalidOperation, TypeError, ValueError):
        return False   # the view's own validation answers a malformed value


class UpdatePayslipReimbBonusView(APIView):
    """HR updates reimbursements and/or bonus on a draft payslip."""

    permission_classes = [IsAuthenticated]

    def put(self, request, pk):
        return self._update(request, pk)

    def patch(self, request, pk):
        return self._update(request, pk)

    def _update(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can update payslip reimbursements.', http_status=403)

        payslip = get_object_or_404(EmployeePayslip.objects.select_related('cycle__branch'), pk=pk)
        if not in_branch_scope(request.user, payslip.cycle):
            return error('You can only edit payslips of your own Company Code.', http_status=403)
        if payslip.status != EmployeePayslip.STATUS_DRAFT or payslip.cycle.status in FINISHED_STATUSES:
            return error('Only draft payslips can be updated.')
        before = _pay_figures(payslip)
        if _sets_loss_of_pay(request.data):
            return error('Loss of pay is not applied in payroll. Record a deduction adjustment instead.')

        settings_obj = PayrollSettings.objects.first()
        updated_fields = ['updated_at']

        # Reimbursements: prefer expense_ids (traceable) over flat amount
        if 'expense_ids' in request.data and settings_obj and settings_obj.enable_reimbursements:
            payslip.reimbursements = _apply_expense_ids(payslip, request.data['expense_ids'])
            updated_fields.append('reimbursements')
        elif 'reimbursements' in request.data and settings_obj and settings_obj.enable_reimbursements:
            try:
                reimb_amount = Decimal(str(request.data['reimbursements']))
            except (InvalidOperation, TypeError, ValueError):
                return error('reimbursements must be a valid number.')
            if reimb_amount < 0:
                return error('Reimbursement amount cannot be negative.')
            payslip.reimbursements = reimb_amount
            updated_fields.append('reimbursements')

        # Bonuses: prefer breakdown (typed) over flat amount
        if 'bonus_breakdown' in request.data and settings_obj and settings_obj.enable_bonuses:
            breakdown = request.data['bonus_breakdown']
            if not isinstance(breakdown, list):
                return error('bonus_breakdown must be a list.')
            try:
                entry_amounts = [Decimal(str(e.get('amount', 0) or 0)) for e in breakdown]
            except (InvalidOperation, TypeError, ValueError):
                return error('bonus_breakdown amounts must be valid numbers.')
            if any(amt < 0 for amt in entry_amounts):
                return error('Bonus amounts cannot be negative.')
            payslip.bonus = sum(entry_amounts, Decimal('0'))
            payslip.bonus_breakdown = breakdown
            updated_fields.extend(['bonus_breakdown', 'bonus'])
        elif 'bonus' in request.data and settings_obj and settings_obj.enable_bonuses:
            try:
                bonus_amount = Decimal(str(request.data['bonus']))
            except (InvalidOperation, TypeError, ValueError):
                return error('bonus must be a valid number.')
            if bonus_amount < 0:
                return error('Bonus amount cannot be negative.')
            payslip.bonus = bonus_amount
            updated_fields.append('bonus')

        other_earnings_total = sum(
            (Decimal(str(v)) for v in payslip.other_earnings.values()),
            Decimal(0),
        )

        if 'lop_days' in request.data:
            try:
                lop_days_value = Decimal(str(request.data['lop_days']))
            except (InvalidOperation, TypeError, ValueError):
                return error('lop_days must be a valid number.')
            if lop_days_value < 0:
                return error('LOP days cannot be negative.')
            if lop_days_value > payslip.total_working_days:
                return error(f'LOP days cannot exceed the {payslip.total_working_days} working days in this cycle.')
            payslip.lop_days = lop_days_value
            # LOP is prorated against the base salary (basic+HRA+special+other)
            # only — never payslip.gross_earnings, which this same view just
            # folded bonus/reimbursements into below and persists. Reading
            # gross_earnings back here on a later, separate edit (e.g. bonus
            # saved first, LOP corrected afterward) would divide by an
            # already-bonus-inflated figure, overcharging LOP against money
            # that was never subject to it in the first place.
            base_salary = payslip.basic + payslip.hra + payslip.special_allowance + other_earnings_total
            per_day = base_salary / payslip.total_working_days if payslip.total_working_days else 0
            payslip.lop_deduction = per_day * payslip.lop_days
            updated_fields.extend(['lop_days', 'lop_deduction'])

        # Same totals as the calculation engine (VPF and structure deductions included, one-time additions added to net).
        updated_fields.extend(recompute_totals(payslip))

        payslip.save(update_fields=list(set(updated_fields)))
        client_ip = get_client_ip(request)
        AuditLog.objects.create(
            user=request.user, action='payroll_payslip_edited', module='payroll', object_id=str(payslip.id),
            changes={'cycle': str(payslip.cycle_id), 'before': before, 'after': _pay_figures(payslip)},
            branch=payslip.cycle.branch.branch_name if payslip.cycle.branch else '', ip_address=client_ip,
        )
        on_payslip_edited(payslip.cycle, request.user, client_ip)
        logger.info('Payslip %s reimb/bonus updated by %s', pk, request.user.email)
        return success('Payslip updated.', EmployeePayslipSerializer(payslip).data)


def _pay_figures(payslip) -> dict:
    """The figures an edit can change, as text, for the audit trail."""
    return {name: f'{Decimal(str(getattr(payslip, name))):.2f}' for name in ('bonus', 'reimbursements', 'lop_days', 'gross_earnings', 'net_pay')}


class ExpenseSummaryForCycleView(APIView):
    """Approved, undisbursed expenses per employee for a payroll cycle (for auto-population)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view this.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        if not in_branch_scope(request.user, cycle):
            return error('This payroll belongs to another Company Code.', http_status=403)
        payslips = list(cycle.payslips.select_related('employee').all())
        if not payslips:
            return success('No payslips in this cycle.', [])

        payslip_ids = [p.id for p in payslips]
        emp_payslip = {p.employee_id: p for p in payslips}

        from apps.hrms.models import Expense
        expenses = Expense.objects.filter(
            employee_id__in=list(emp_payslip.keys()),
            status='approved',
        ).filter(
            django_models.Q(disbursed_in_payslip__isnull=True) |
            django_models.Q(disbursed_in_payslip_id__in=payslip_ids)
        ).select_related('employee').order_by('expense_date')

        by_employee = defaultdict(list)
        for exp in expenses:
            by_employee[exp.employee_id].append(exp)

        result = []
        for emp_id, payslip in emp_payslip.items():
            emp_expenses = by_employee.get(emp_id, [])
            if not emp_expenses:
                continue
            result.append({
                'payslip_id': str(payslip.id),
                'employee_id': str(emp_id),
                'employee_name': payslip.employee.full_name,
                'employee_code': payslip.employee.employee_id,
                'current_reimbursements': str(payslip.reimbursements),
                'expenses': [
                    {
                        'id': str(e.id),
                        'title': e.title,
                        'category': e.category,
                        'amount': str(e.amount),
                        'expense_date': str(e.expense_date),
                        'already_included': e.disbursed_in_payslip_id == payslip.id,
                    }
                    for e in emp_expenses
                ],
            })

        return success('Expense summary retrieved.', result)


class ReferralBonusSummaryForCycleView(APIView):
    """Approved referral bonuses per employee for auto-populating payroll bonus entries."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view this.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        if not in_branch_scope(request.user, cycle):
            return error('This payroll belongs to another Company Code.', http_status=403)
        payslips = list(cycle.payslips.select_related('employee').all())
        if not payslips:
            return success('No payslips in this cycle.', [])

        emp_payslip = {p.employee_id: p for p in payslips}

        from apps.recruitment.models import ReferralBonus
        referral_bonuses = ReferralBonus.objects.filter(
            referrer_id__in=list(emp_payslip.keys()),
            status='approved',
        ).select_related('referrer', 'candidate')

        by_referrer = defaultdict(list)
        for bonus in referral_bonuses:
            by_referrer[bonus.referrer_id].append(bonus)

        result = []
        for emp_id, payslip in emp_payslip.items():
            bonuses = by_referrer.get(emp_id, [])
            if not bonuses:
                continue
            result.append({
                'payslip_id': str(payslip.id),
                'employee_id': str(emp_id),
                'employee_name': payslip.employee.full_name,
                'employee_code': payslip.employee.employee_id,
                'referral_bonuses': [
                    {
                        'id': str(b.id),
                        'bonus_amount': str(b.bonus_amount),
                        'candidate_name': getattr(b.candidate, 'full_name', None) or str(b.candidate),
                    }
                    for b in bonuses
                ],
            })

        return success('Referral bonus summary retrieved.', result)


class DispatchPayslipsView(APIView):
    """Publish all draft payslips of a cycle to their employees and open the query window (services_payslip_dispatch). While
    payslip emails are switched off (PAYSLIP_EMAIL_ENABLED) nobody is emailed and the answer says so."""

    permission_classes = [IsAuthenticated]

    def post(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can dispatch payslips.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        if not _is_admin(request.user):
            branch_obj = _resolve_user_branch(request.user)
            if branch_obj is None or cycle.branch_id != branch_obj.pk:
                return error('You can only dispatch payslips for your own Company Code.', http_status=403)
        try:
            result = dispatch_payslips(cycle.pk, request.user, get_client_ip(request))
        except DispatchRefused as refused:
            return error(str(refused), http_status=refused.http_status)

        logger.info(
            'Payslips dispatched for cycle %s by user %s (emailed: %s). Query window closes %s',
            cycle_pk, request.user.pk, result.is_emailed, result.query_deadline,
        )
        closes = f'Employee query window closes at {result.query_deadline.strftime("%d-%m-%Y %H:%M UTC")}.'
        message = (
            f'Payslips dispatched. {closes}' if result.is_emailed
            else f'Payslips processed. Email notifications are temporarily disabled, so no email was sent. {closes}'
        )
        return success(message, {'query_deadline': result.query_deadline, 'emails_sent': result.is_emailed})


def _payslip_block(user):
    """Own-payslip access stays closed until the joining date (see services_lifecycle_status)."""
    from apps.accounts.services_lifecycle_status import ACTION_PAYSLIP, block_message

    return block_message(user, ACTION_PAYSLIP)


class MyPayslipsView(APIView):
    """Employee view — list their own payslips."""

    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)
        blocked = _payslip_block(request.user)
        if blocked:
            return error(blocked, http_status=403)

        # A draft is not the employee's yet (the payroll committee can still change it): it appears once dispatched.
        payslips = EmployeePayslip.objects.filter(
            employee=request.user,
        ).exclude(status=EmployeePayslip.STATUS_DRAFT).select_related('cycle').order_by('-cycle__cycle_start')

        page_obj, paginator = paginate(payslips, request)
        serializer = EmployeePayslipSerializer(page_obj.object_list, many=True)
        return success(
            'Your payslips retrieved.',
            paginated_data(paginator, page_obj, serializer.data),
        )


class AcknowledgePayslipView(APIView):
    """Employee acknowledges their payslip (no query)."""

    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, pk):
        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)
        blocked = _payslip_block(request.user)
        if blocked:
            return error(blocked, http_status=403)

        payslip = get_object_or_404(EmployeePayslip, pk=pk, employee=request.user)
        if payslip.status != EmployeePayslip.STATUS_SENT:
            return error('Payslip is not in a state that can be acknowledged.')

        payslip.status = EmployeePayslip.STATUS_ACKNOWLEDGED
        payslip.save(update_fields=['status', 'updated_at'])
        return success('Payslip acknowledged.')


class MyPayslipPdfView(APIView):
    """Streams a real, on-demand-rendered PDF for the caller's own payslip
    (see services_payslip_pdf.py — no cycle-run step ever populates the
    payslip_pdf FileField, so this generates from the payslip's real
    stored figures instead of relying on that field)."""

    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request, pk):
        from apps.payroll.services_payslip_pdf import payslip_pdf_file

        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)
        blocked = _payslip_block(request.user)
        if blocked:
            return error(blocked, http_status=403)

        # A draft is not the employee's yet: the payroll committee can still change it. It is theirs once dispatched.
        payslip = get_object_or_404(EmployeePayslip.objects.exclude(status=EmployeePayslip.STATUS_DRAFT), pk=pk, employee=request.user)
        filename, pdf_bytes = payslip_pdf_file(payslip)
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


class MyForm16PdfView(APIView):
    """Streams a real, on-demand-rendered annual "Form 16" tax summary PDF
    for the caller's own financial year, built entirely from their own real
    EmployeePayslip rows and EmployeeTaxDeclaration — see
    services_form16_pdf.py for exactly what this is (and is not)."""

    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request, fy_start_year: int):
        from datetime import date
        from apps.accounts.utils import get_company_financial_year_config
        from apps.payroll.models import EmployeeTaxDeclaration
        from apps.payroll.services_form16_pdf import render_form16_pdf

        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)

        config = get_company_financial_year_config()
        month_names = [
            'January', 'February', 'March', 'April', 'May', 'June',
            'July', 'August', 'September', 'October', 'November', 'December',
        ]
        fy_start_month = month_names.index(config['financial_year_start_month']) + 1
        fy_start_date = date(fy_start_year, fy_start_month, 1)
        fy_end_date = date(fy_start_year + 1, fy_start_month, 1)

        payslips = list(
            EmployeePayslip.objects
            .filter(employee=request.user, cycle__cycle_start__gte=fy_start_date, cycle__cycle_start__lt=fy_end_date)
            .select_related('cycle')
            .order_by('cycle__cycle_start')
        )
        if not payslips:
            return error('No payslips found for this financial year.', http_status=404)

        declaration = EmployeeTaxDeclaration.objects.filter(
            employee=request.user, financial_year_start=fy_start_year,
        ).first()
        regime_label = (
            'New Tax Regime' if not declaration or declaration.tax_regime == 'new' else 'Old Tax Regime'
        )

        fy_label = f'{fy_start_year}-{str(fy_start_year + 1)[-2:]}'
        pdf_bytes = render_form16_pdf(
            request.user, fy_label, payslips, regime_label,
            declaration.declared_investments if declaration else {},
        )
        filename = f'form16-FY{fy_label}.pdf'
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


class LogPayslipDownloadView(APIView):
    """Records an audit-trail entry when an employee downloads their own
    payslip PDF — backs the "Downloads are ... recorded in the audit trail"
    notice on the ESS Payslips screen. The frontend calls this right before
    opening payslip_pdf. Employer-side viewing/download of another
    employee's payslip already goes through payroll.view-gated endpoints and
    isn't logged here."""

    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def post(self, request, pk):
        from apps.accounts.models import AuditLog
        from core.responses import get_client_ip

        payslip = get_object_or_404(EmployeePayslip, pk=pk, employee=request.user)

        AuditLog.objects.create(
            user=request.user, action='payslip_downloaded', module='payroll',
            object_id=str(payslip.id),
            changes={'cycle': str(payslip.cycle_id), 'net_pay': str(payslip.net_pay)},
            branch=request.user.branch or '',
            ip_address=get_client_ip(request),
        )
        return success('Download recorded.')


