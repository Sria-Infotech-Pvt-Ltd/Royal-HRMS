import logging
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import models as django_models, transaction
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.responses import success, error
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from apps.branch.models import Branch
from apps.payroll.models import (
    PayrollCycle,
    EmployeePayslip,
    PayslipQuery,
    PayrollSettings,
    StatutoryConfig,
)
from apps.payroll.notifications import notify_query_raised, notify_query_resolved
from apps.payroll.serializers import EmployeePayslipSerializer, PayslipQuerySerializer
from apps.payroll.views.cycles import (
    _is_admin, component_gross, esi_employee_share, payslip_lop_deducted, payslip_salary_days,
    recompute_payslip_totals,
)
from apps.payroll.services_payroll_approval import (
    cycle_in_scope, employee_branch_in_scope, payroll_branch_ids,
)
from apps.payroll.views.employee_salary import _resolve_employee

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
        if not employee_branch_in_scope(request.user, employee):
            return error('Access denied.', http_status=403)

        payslips = EmployeePayslip.objects.filter(
            employee=employee,
        ).select_related('cycle', 'salary_structure', 'employee__profile').order_by('-cycle__cycle_start')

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
        if not cycle_in_scope(request.user, cycle):
            return error('Payroll cycle not found.', http_status=404)
        payslips = cycle.payslips.select_related('employee__profile').order_by('employee__full_name')

        page_obj, paginator = paginate(payslips, request)
        serializer = EmployeePayslipSerializer(page_obj.object_list, many=True)
        from apps.payroll.services_payslip_checks import cycle_totals
        data = paginated_data(paginator, page_obj, serializer.data)
        data['totals'] = cycle_totals(cycle.payslips.all())
        return success('Payslips retrieved.', data)


class PayslipDetailView(APIView):
    """Get a single payslip. Employee can only see their own."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        payslip = get_object_or_404(EmployeePayslip.objects.select_related('employee__profile', 'cycle'), pk=pk)

        is_own = payslip.employee_id == request.user.id
        if not _has_perm(request.user, 'payroll.view'):
            if not is_own:
                return error('You can only view your own payslips.', http_status=403)
            # Same rules as My Payslips: payroll.view_own, and no drafts —
            # a payslip is visible to its employee only once it's sent.
            if not _has_perm(request.user, 'payroll.view_own'):
                return error('You do not have permission to view payslips.', http_status=403)
            if payslip.status == EmployeePayslip.STATUS_DRAFT:
                return error('Payslip not found.', http_status=404)
        # Same branch scoping as CyclePayslipListView: without settings.edit,
        # only payslips of your own branch's cycles (your own payslip always).
        if not is_own and not cycle_in_scope(request.user, payslip.cycle):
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

        payslip = get_object_or_404(EmployeePayslip.objects.select_related('cycle__branch__state', 'employee'), pk=pk)
        if not cycle_in_scope(request.user, payslip.cycle):
            return error('Payslip not found.', http_status=404)
        if payslip.status != EmployeePayslip.STATUS_DRAFT:
            return error('Only draft payslips can be updated.')

        settings_obj = PayrollSettings.objects.first()
        updated_fields = ['updated_at']

        # Reimbursements: prefer expense_ids (traceable) over flat amount
        if 'expense_ids' in request.data and settings_obj and settings_obj.enable_reimbursements:
            payslip.reimbursements = _apply_expense_ids(payslip, request.data['expense_ids'])
            updated_fields.append('reimbursements')
        elif 'reimbursements' in request.data and settings_obj and settings_obj.enable_reimbursements:
            try:
                payslip.reimbursements = Decimal(str(request.data['reimbursements']))
            except (InvalidOperation, TypeError, ValueError):
                return error('reimbursements must be a valid number.')
            updated_fields.append('reimbursements')

        # Bonuses: prefer breakdown (typed) over flat amount
        if 'bonus_breakdown' in request.data and settings_obj and settings_obj.enable_bonuses:
            breakdown = request.data['bonus_breakdown']
            if not isinstance(breakdown, list):
                return error('bonus_breakdown must be a list.')
            try:
                payslip.bonus = sum(
                    (Decimal(str(e.get('amount', 0) or 0)) for e in breakdown),
                    Decimal('0'),
                )
            except (InvalidOperation, TypeError, ValueError):
                return error('bonus_breakdown amounts must be valid numbers.')
            payslip.bonus_breakdown = breakdown
            updated_fields.extend(['bonus_breakdown', 'bonus'])
        elif 'bonus' in request.data and settings_obj and settings_obj.enable_bonuses:
            try:
                payslip.bonus = Decimal(str(request.data['bonus']))
            except (InvalidOperation, TypeError, ValueError):
                return error('bonus must be a valid number.')
            updated_fields.append('bonus')

        if 'lop_days' in request.data:
            try:
                payslip.lop_days = Decimal(str(request.data['lop_days']))
            except (InvalidOperation, TypeError, ValueError):
                return error('lop_days must be a valid number.')
            # Per-day rate on the salary components only, as in processing —
            # never on a bonus / reimbursement already added to gross.
            # Divisor saved with this payslip (its Salary Days Basis when computed).
            gross = component_gross(payslip)
            divisor = payslip_salary_days(payslip)[1]
            per_day = gross / divisor if divisor else 0
            # LOP deduction setting saved with the payslip: off = recorded, not deducted.
            payslip.lop_deduction = per_day * payslip.lop_days if payslip_lop_deducted(payslip) else Decimal('0')
            # PF, PT and LWF don't depend on LOP days; the employee ESI share
            # does (daily-wage exemption), so it is re-evaluated — with the ESI
            # rules of the state the payslip was computed for, not the
            # employee's current branch (see _payslip_statutory).
            if payslip.esi_employer:
                statutory, branch_name = _payslip_statutory(payslip)
                if statutory is None:
                    return error(
                        f"LOP can't be changed accurately: no statutory (ESI) settings were found for the state of "
                        f"branch '{branch_name or 'not set'}' this payslip was computed for. Set them up in "
                        'Payroll Config → Statutory, or Recompute the payroll run.')
                payslip.esi_employee = esi_employee_share(payslip, statutory)
            else:
                payslip.esi_employee = Decimal('0')      # ESI did not apply when computed (unchanged rule)
            updated_fields.extend(['lop_days', 'lop_deduction', 'esi_employee'])

        recompute_payslip_totals(payslip)
        updated_fields.extend(['gross_earnings', 'total_deductions', 'net_pay'])

        payslip.save(update_fields=list(set(updated_fields)))
        logger.info('Payslip %s reimb/bonus updated by %s', pk, request.user.email)
        return success('Payslip updated.', EmployeePayslipSerializer(payslip).data)


def _payslip_statutory(payslip):
    """(StatutoryConfig or None, branch name) for the branch the payslip was
    computed for: the run's branch for a branch run (a stored link, safe if the
    branch is renamed), else the branch saved on the payslip, and only then the
    employee's current branch."""
    branch = payslip.cycle.branch if payslip.cycle.branch_id else None
    if branch is None:
        name = (payslip.identity_snapshot or {}).get('branch') or payslip.employee.branch
        branch = Branch.objects.filter(branch_name=name).select_related('state').first() if name else None
        if branch is None:
            return None, name
    statutory = StatutoryConfig.objects.filter(state=branch.state).first() if branch.state_id else None
    return statutory, branch.branch_name


class ExpenseSummaryForCycleView(APIView):
    """Approved, undisbursed expenses per employee for a payroll cycle (for auto-population)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view this.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        if not cycle_in_scope(request.user, cycle):
            return error('Payroll cycle not found.', http_status=404)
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
        if not cycle_in_scope(request.user, cycle):
            return error('Payroll cycle not found.', http_status=404)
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
    """Mark all draft payslips in a cycle as sent and open the query window."""

    permission_classes = [IsAuthenticated]

    def post(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can dispatch payslips.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        if not cycle_in_scope(request.user, cycle):
            return error('Payroll cycle not found.', http_status=404)
        from apps.payroll.views.cycles import _REAPPROVAL_MESSAGE, reapproval_required
        if reapproval_required(cycle, request):
            return error(_REAPPROVAL_MESSAGE, http_status=409)
        if cycle.status != PayrollCycle.STATUS_PAYSLIPS_GENERATED:
            return error('Payslips must be generated before dispatching.')

        settings_obj = PayrollSettings.objects.first()
        window_hours = settings_obj.employee_query_window_hours if settings_obj else 24

        now = timezone.now()
        deadline = now + timedelta(hours=window_hours)

        # Captured before the bulk .update() below — a queryset .update()
        # doesn't fire post_save signals, and by the time it's applied these
        # rows are no longer status=STATUS_DRAFT, so this is the only chance
        # to know which employees were actually just dispatched to.
        dispatched_payslips = list(
            cycle.payslips.filter(status=EmployeePayslip.STATUS_DRAFT).select_related('employee')
        )

        cycle.payslips.filter(status=EmployeePayslip.STATUS_DRAFT).update(
            status=EmployeePayslip.STATUS_SENT,
            sent_at=now,
            query_deadline=deadline,
        )
        cycle.status = PayrollCycle.STATUS_QUERY_WINDOW_OPEN
        cycle.query_window_closes_at = deadline
        cycle.save(update_fields=['status', 'query_window_closes_at', 'updated_at'])

        # Store each payslip's PDF in the background (private storage). If the task
        # can't be queued, the PDF is built the first time it is downloaded.
        from django.db import connection
        schema, cycle_id = connection.schema_name, str(cycle.pk)

        def _queue_pdfs():
            try:
                from apps.payroll.tasks import generate_payslip_pdfs
                generate_payslip_pdfs.apply_async(args=[schema, cycle_id], retry=False, ignore_result=True)
            except Exception:
                logger.warning('Payslip PDF task not queued for cycle %s; PDFs will be built on download.', cycle_id)
        transaction.on_commit(_queue_pdfs)

        from apps.notifications.signals import _notify, _send_lifecycle_email
        for payslip in dispatched_payslips:
            employee = payslip.employee
            _notify(employee, 'Payslip Ready',
                    f'Your payslip for {cycle.cycle_start.strftime("%B %Y")} is ready to view.',
                    'payslip_dispatched', 'payroll', str(payslip.id))
            _send_lifecycle_email(employee, 'payslip_dispatched', {
                'employee_name': employee.full_name or employee.email,
                'cycle_month':   cycle.cycle_start.strftime('%B %Y'),
                'net_pay':       f'{payslip.net_pay:.2f}',
                'query_deadline': deadline.strftime('%d %b %Y, %H:%M'),
            })

        logger.info(
            'Payslips dispatched for cycle %s by %s. Query window closes %s',
            cycle_pk, request.user.email, deadline,
        )
        return success(
            f'Payslips dispatched. Employee query window closes at {deadline.strftime("%Y-%m-%d %H:%M UTC")}.',
            {'query_deadline': deadline},
        )


class MyPayslipsView(APIView):
    """Employee view — list their own payslips."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)

        # Drafts stay with payroll until they're sent to the employee.
        payslips = EmployeePayslip.objects.filter(
            employee=request.user,
        ).exclude(status=EmployeePayslip.STATUS_DRAFT).select_related(
            'cycle', 'employee__profile',
        ).order_by('-cycle__cycle_start')

        page_obj, paginator = paginate(payslips, request)
        serializer = EmployeePayslipSerializer(page_obj.object_list, many=True)
        return success(
            'Your payslips retrieved.',
            paginated_data(paginator, page_obj, serializer.data),
        )


class AcknowledgePayslipView(APIView):
    """Employee acknowledges their payslip (no query)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)

        payslip = get_object_or_404(EmployeePayslip, pk=pk, employee=request.user)
        if payslip.status != EmployeePayslip.STATUS_SENT:
            return error('Payslip is not in a state that can be acknowledged.')

        payslip.status = EmployeePayslip.STATUS_ACKNOWLEDGED
        payslip.save(update_fields=['status', 'updated_at'])
        return success('Payslip acknowledged.')


def _queries_in_scope(user, qs):
    """
    Branch scoping for HR, same rule as CyclePayslipListView / PayslipDetailView:
    without settings.edit, only queries on payslips of your own branch's cycles.
    """
    ids = payroll_branch_ids(user)
    if ids is None:
        return qs
    return qs.filter(payslip__cycle__branch_id__in=ids)


class PayslipQueryListView(APIView):
    """
    GET  — HR (payroll.view): open queries in their scope. Everyone else, or
           ?mine=1: the user's own queries in any status (their history).
    POST — employee raises a query on their own payslip.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        base = PayslipQuery.objects.select_related(
            'payslip', 'payslip__cycle', 'payslip__employee', 'raised_by', 'resolved_by',
        ).order_by('-created_at')
        mine = str(request.query_params.get('mine', '')).lower() in ('1', 'true', 'yes')
        if _has_perm(request.user, 'payroll.view') and not mine:
            queries = _queries_in_scope(request.user, base.filter(status=PayslipQuery.STATUS_OPEN))
        else:
            queries = base.filter(raised_by=request.user)

        serializer = PayslipQuerySerializer(queries, many=True)
        return success('Queries retrieved.', serializer.data)

    def post(self, request):
        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)

        payslip_id = request.data.get('payslip')
        description = str(request.data.get('description') or '').strip()

        if not payslip_id or not description:
            return error('payslip and description are required.')
        if len(description) > 2000:
            return error('Please keep the query under 2000 characters.')

        with transaction.atomic():
            # Row lock: two quick submissions can't both pass the status check
            # and create two queries (or two rounds of notifications).
            payslip = get_object_or_404(
                EmployeePayslip.objects.select_for_update(), pk=payslip_id, employee=request.user,
            )

            if payslip.status not in [EmployeePayslip.STATUS_SENT, EmployeePayslip.STATUS_ACKNOWLEDGED]:
                return error('Queries can only be raised on sent payslips.')

            if payslip.query_deadline and timezone.now() > payslip.query_deadline:
                return error('The query window for this payslip has closed.')

            query = PayslipQuery.objects.create(
                payslip=payslip,
                raised_by=request.user,
                description=description,
            )
            payslip.status = EmployeePayslip.STATUS_QUERIED
            payslip.save(update_fields=['status', 'updated_at'])
            transaction.on_commit(lambda: notify_query_raised(query))

        logger.info('Payslip query raised by %s on payslip %s', request.user.email, payslip_id)
        return success('Query raised.', PayslipQuerySerializer(query).data, http_status=201)


class PayslipQueryResolveView(APIView):
    """HR resolves an open payslip query (within their branch scope)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can resolve queries.', http_status=403)

        in_scope = _queries_in_scope(
            request.user,
            PayslipQuery.objects.select_related('payslip', 'payslip__cycle', 'raised_by'),
        )
        resolution_note = str(request.data.get('resolution_note') or '').strip()
        if not resolution_note:
            # Checked before the lookup only for a clean message; scope is still enforced below.
            if not in_scope.filter(pk=pk, status=PayslipQuery.STATUS_OPEN).exists():
                return error('Query not found.', http_status=404)
            return error('resolution_note is required.')

        with transaction.atomic():
            query = get_object_or_404(in_scope.select_for_update(of=('self',)), pk=pk, status=PayslipQuery.STATUS_OPEN)
            query.status = PayslipQuery.STATUS_RESOLVED
            query.resolved_by = request.user
            query.resolution_note = resolution_note
            query.save(update_fields=['status', 'resolved_by', 'resolution_note', 'updated_at'])

            query.payslip.status = EmployeePayslip.STATUS_RESOLVED
            query.payslip.save(update_fields=['status', 'updated_at'])
            transaction.on_commit(lambda: notify_query_resolved(query))

        logger.info('Query %s resolved by %s', pk, request.user.email)
        return success('Query resolved.', PayslipQuerySerializer(query).data)
