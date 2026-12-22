import logging
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated

from core.responses import success, error, first_error
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from apps.payroll.models import PayrollAdjustment
from apps.payroll.serializers import PayrollAdjustmentSerializer
from apps.accounts.models import User
from apps.payroll import services_adjustment_import as adj_imp
from apps.payroll.audit import log_change
from apps.payroll.services_structure_import import read_rows
from apps.payroll.views.structures import _SampleMixin

logger = logging.getLogger(__name__)

_ALLOWED_TYPES = {PayrollAdjustment.ADDITION, PayrollAdjustment.DEDUCTION, PayrollAdjustment.ARREAR}


def _parse_month(value) -> date | None:
    """Parse YYYY-MM or YYYY-MM-DD string to the first of that month."""
    if not value:
        return None
    try:
        parts = str(value).split('-')
        return date(int(parts[0]), int(parts[1]), 1)
    except (IndexError, ValueError, TypeError):
        return None


def _audit_fields(adjustment, employee) -> dict:
    """What payroll_adjustment_added / _removed record (actor and IP come from log_change)."""
    return {'employee_id': employee.employee_id or str(employee.pk), 'branch': employee.branch or '',
            'month': adjustment.month.strftime('%Y-%m'), 'type': adjustment.type,
            'label': adjustment.label, 'amount': f'{Decimal(adjustment.amount):.2f}'}


def _branch_scope(user):
    """(scope, error response). Company-wide payroll users (settings.edit /
    superuser) see every adjustment; everyone else only their own branch's
    employees — the same rule as payroll cycles and the salary list."""
    from apps.payroll.views.cycles import _is_admin
    if _is_admin(user):
        return None, None
    if not user.branch:
        return None, error('Your account is not assigned to a branch. Contact an administrator.', http_status=400)
    return user.branch, None


def _in_scope(qs, user):
    from apps.payroll.services_payroll_approval import salary_branch_names
    branch, problem = _branch_scope(user)
    if branch is None and not problem:
        return qs, None                                  # company-wide payroll user
    # Own branch plus any branches given in Payroll Branch Access (None = all).
    names = salary_branch_names(user)
    if names is not None and not names:
        return None, problem
    return (qs if names is None else qs.filter(employee__branch__in=names)), None


class PayrollAdjustmentListCreateView(APIView):
    """
    GET  /payroll/adjustments/?month=2026-07  — list adjustments for a month
    POST /payroll/adjustments/                — create a single adjustment
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Access denied.', http_status=403)
        month = _parse_month(request.query_params.get('month'))
        qs = PayrollAdjustment.objects.select_related('employee', 'created_by').order_by(
            'month', 'employee__full_name', 'type',
        )
        if month:
            qs = qs.filter(month=month)
        qs, problem = _in_scope(qs, request.user)
        if problem:
            return problem

        # Month-level totals across ALL matching rows (not just the current
        # page) — one DB-side aggregate query, not a Python sum over fetched
        # rows, so it stays correct and cheap regardless of how many
        # adjustments exist for the month.
        totals = qs.aggregate(
            total_additions=Sum(
                'amount',
                filter=Q(type__in=[PayrollAdjustment.ADDITION, PayrollAdjustment.ARREAR]),
            ),
            total_deductions=Sum('amount', filter=Q(type=PayrollAdjustment.DEDUCTION)),
        )

        # 10/page default for this screen specifically — core.pagination's
        # own default (20) is untouched for every other endpoint using it.
        page_obj, paginator = paginate(qs, request, default_page_size=10)
        serializer = PayrollAdjustmentSerializer(page_obj.object_list, many=True)

        data = paginated_data(paginator, page_obj, serializer.data)
        data['total_additions'] = totals['total_additions'] or Decimal('0')
        data['total_deductions'] = totals['total_deductions'] or Decimal('0')
        return success('Adjustments retrieved.', data)

    def post(self, request):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can add payroll adjustments.', http_status=403)

        data = request.data.copy()
        employee_code = data.get('employee_code')
        if employee_code and not data.get('employee'):
            # Same resolution the bulk-import path already uses — the
            # "Add Adjustment" UI form only collects an employee code
            # (like the bulk-import CSV), not a raw employee id.
            try:
                employee = User.objects.get(employee_id__iexact=str(employee_code).strip(), is_active=True)
            except User.DoesNotExist:
                return error(f'No active employee found with code "{employee_code}".')
            except User.MultipleObjectsReturned:
                return error(f'Multiple employees matched code "{employee_code}".')
            data['employee'] = str(employee.id)

        # The "Add Adjustment" UI form sends month as "YYYY-MM" (same shape
        # the GET list/bulk-import query param already accepts via
        # _parse_month() below) — DRF's plain DateField only accepts strict
        # YYYY-MM-DD, so normalise here before validation using the same
        # helper rather than duplicating date-parsing logic.
        month_raw = data.get('month')
        if month_raw:
            parsed_month = _parse_month(month_raw)
            if parsed_month:
                data['month'] = parsed_month.isoformat()

        serializer = PayrollAdjustmentSerializer(data=data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        from apps.payroll.services_payroll_approval import salary_branch_names, salary_employee_in_scope
        branch, problem = _branch_scope(request.user)
        names = salary_branch_names(request.user)
        if problem and names is not None and not names:
            return problem
        employee = serializer.validated_data['employee']
        if (branch is not None or problem) and not (employee.branch and salary_employee_in_scope(request.user, employee)):
            return error('You can only add adjustments for employees in your payroll branches.', http_status=403)
        month = serializer.validated_data['month']
        # The month's payroll runs stay row-locked until the adjustment and its audit entry are
        # saved, so a run can't be finalised in between (same lock as Payroll Days).
        with transaction.atomic():
            locked = adj_imp.lock_problem(employee, month, adj_imp.month_cycles(month, for_update=True))
            if locked:
                return error(locked)
            if serializer.validated_data.get('type') == PayrollAdjustment.PA_RELEASE:
                # Performance Allowance release: only from the outstanding balance, less releases
                # already entered (one amount is never released twice). Paid through the month's
                # payroll run — its approvals, review, dispatch and bank transfer.
                from apps.payroll.services_pa_withholding import release_problem
                User.objects.select_for_update().filter(pk=employee.pk).first()   # one release check at a time
                problem = release_problem(employee.id, serializer.validated_data.get('amount'), month)
                if problem:
                    return error(problem)
                adjustment = serializer.save(created_by=request.user)
                log_change(request, 'payroll_pa_release_added', adjustment.pk, None, {
                    'employee_id': employee.employee_id, 'month': adjustment.month.strftime('%Y-%m'),
                    'amount': str(adjustment.amount), 'label': adjustment.label})
            else:
                adjustment = serializer.save(created_by=request.user)
                log_change(request, 'payroll_adjustment_added', adjustment.pk, None,
                           _audit_fields(adjustment, employee), extra={'source': 'manual'},
                           branch=employee.branch)
        logger.info('PayrollAdjustment %s created by %s', adjustment.id, request.user.email)
        return success('Adjustment added.', PayrollAdjustmentSerializer(adjustment).data, http_status=201)


class PayrollAdjustmentDeleteView(APIView):
    """DELETE /payroll/adjustments/<pk>/"""
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can delete payroll adjustments.', http_status=403)
        # Out-of-branch adjustments answer 404, the same as missing ones.
        qs, problem = _in_scope(PayrollAdjustment.objects.all(), request.user)
        if problem:
            return problem
        with transaction.atomic():
            # Row lock: two deletes at once → one deletes (and audits), the other gets 404.
            adjustment = get_object_or_404(
                qs.select_for_update(of=('self',)).select_related('employee'), pk=pk)
            locked = adj_imp.lock_problem(adjustment.employee, adjustment.month,
                                          adj_imp.month_cycles(adjustment.month, for_update=True), verb='deleted')
            if locked:
                return error(locked)
            if adjustment.type == PayrollAdjustment.PA_RELEASE:
                log_change(request, 'payroll_pa_release_removed', adjustment.pk, {
                    'employee_id': adjustment.employee.employee_id, 'month': adjustment.month.strftime('%Y-%m'),
                    'amount': str(adjustment.amount), 'label': adjustment.label}, None)
            else:
                log_change(request, 'payroll_adjustment_removed', adjustment.pk,
                           _audit_fields(adjustment, adjustment.employee), None,
                           branch=adjustment.employee.branch)
            adjustment.delete()
        logger.info('PayrollAdjustment %s deleted by %s', pk, request.user.email)
        return success('Adjustment deleted.')


class PayrollAdjustmentBulkImportView(APIView):
    """
    POST /payroll/adjustments/bulk-import/?month=2026-07 (multipart "file", .csv/.xlsx)
    Columns: Employee Code, Type (addition/deduction/arrear), Label, Amount.
    dry_run=true returns the preview and saves nothing. The confirm request
    re-reads and re-validates the whole file and saves nothing if any row has
    an error (services_adjustment_import).
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can bulk-import adjustments.', http_status=403)

        month = _parse_month(request.query_params.get('month') or request.data.get('month'))
        if not month:
            return error('Choose the payroll month (YYYY-MM, e.g. 2026-07).')

        uploaded = request.FILES.get('file')
        if not uploaded:
            return error('Attach a CSV or Excel (.xlsx) file.')
        rows, problem = read_rows(uploaded, adj_imp.COLUMNS, adj_imp.REQUIRED)
        if problem:
            return error(problem)

        from apps.payroll.views.cycles import _is_admin
        admin = _is_admin(request.user)
        from apps.payroll.services_payroll_approval import salary_employee_in_scope
        plan = adj_imp.plan(rows, month=month,
                            in_scope=lambda emp: admin or (bool(emp.branch) and salary_employee_in_scope(request.user, emp)))
        data = lambda: {'month': month.strftime('%Y-%m'), 'summary': adj_imp.summarise(plan),
                        'rows': adj_imp.public(plan)}
        if str(request.data.get('dry_run', '')).lower() in ('1', 'true', 'yes'):
            return success('Preview ready. Nothing has been saved yet.', data())

        bad = adj_imp.summarise(plan)[adj_imp.ERROR]
        if bad:
            return error(f'{bad} of {len(plan)} row(s) have errors. Nothing was imported — fix them and '
                         'upload the file again.', data=data())
        # All or nothing: re-check every row against the month's payroll runs, row-locked until the
        # adjustments and their audit entries are saved (a run finalised after the preview blocks the file).
        with transaction.atomic():
            cycles = adj_imp.month_cycles(month, for_update=True)
            for r in plan:
                if r['status'] == adj_imp.CREATE:
                    locked = adj_imp.lock_problem(r['_employee'], month, cycles)
                    if locked:
                        r.update(status=adj_imp.ERROR, message=locked)
            bad = adj_imp.summarise(plan)[adj_imp.ERROR]
            if bad:
                return error(f'{bad} of {len(plan)} row(s) have errors. Nothing was imported — fix them and '
                             'upload the file again.', data=data())
            imported = adj_imp.apply(plan, month=month, user=request.user)
            for r in plan:
                if r['status'] == 'created':
                    log_change(request, 'payroll_adjustment_added', r['_adjustment'].pk, None,
                               _audit_fields(r['_adjustment'], r['_employee']), extra={'source': 'import'},
                               branch=r['_employee'].branch)
            log_change(request, 'payroll_adjustments_imported', '', None, {
                'month': month.strftime('%Y-%m'), 'imported': imported,
                'employees': sorted({r['employee_code'] for r in plan if r['status'] == 'created'}),
            })
        logger.info('Bulk import: %d adjustments created for month %s by %s', imported, month, request.user.email)
        return success(f'{imported} adjustment(s) imported.', {'imported': imported, 'row_errors': [], **data()},
                       http_status=201)


class PayrollAdjustmentImportSampleView(_SampleMixin, APIView):
    """GET ?format=csv|xlsx — template for the adjustments import."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can bulk-import adjustments.', http_status=403)
        return self.sample_response(request, adj_imp.HEADERS, adj_imp.SAMPLE_ROWS,
                                    'Adjustments', 'payroll_adjustments_import_sample')
