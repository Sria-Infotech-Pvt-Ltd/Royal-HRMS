import logging
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404

from core.responses import success, error, first_error
from core.permissions import has_perm as _has_perm, is_branch_restricted
from apps.payroll.audit import log_change, snapshot
from apps.payroll.models import BranchPayrollConfig, clean_payslip_hidden
from apps.payroll.serializers import BranchPayrollConfigSerializer
from apps.branch.models import Branch

logger = logging.getLogger(__name__)

_WORKING = BranchPayrollConfig.SALARY_DAYS_WORKING


def _calc_settings(config):
    """(Salary Days Basis, LOP deduction, proration method, rounding, PF wages, PF rounding,
    PA withholding, non-payable weekdays) — what payslips are computed with."""
    if config is None:
        return (_WORKING, True, BranchPayrollConfig.PRORATION_GROSS_LOP, BranchPayrollConfig.ROUND_NONE,
                BranchPayrollConfig.PF_WAGES_MONTHLY, BranchPayrollConfig.ROUND_NONE, False, ())
    return (config.salary_days_basis or _WORKING, config.lop_deduction_enabled is not False,
            config.proration_method or BranchPayrollConfig.PRORATION_GROSS_LOP,
            config.earned_rounding or BranchPayrollConfig.ROUND_NONE,
            config.pf_wages_on or BranchPayrollConfig.PF_WAGES_MONTHLY,
            config.pf_rounding or BranchPayrollConfig.ROUND_NONE,
            config.withhold_performance_allowance is True,
            tuple(w for w in BranchPayrollConfig.WEEKDAYS if w in config.excluded_weekdays()))


def payslip_components_denied(user, data, current, branch) -> str | None:
    """Why `user` may not change payslip components with this request, or None.
    Only for the payslip components setting (the rest of Branch Config keeps its existing
    permissions): a branch-limited role (Branch Admin) may change them for its own branch
    only, and never the company default (branch None). Sending the current value unchanged
    is always allowed."""
    if 'payslip_hidden' not in data or not is_branch_restricted(user):
        return None
    try:
        requested = clean_payslip_hidden(data.get('payslip_hidden'), allow_none=branch is not None)
    except ValueError:
        requested = data.get('payslip_hidden')          # invalid: counts as a change
    if requested == current:
        return None
    if branch is None:
        return ('Company payslip components can be changed by the System Admin only. '
                'Set them for your own branch in Branch Config.')
    own = (getattr(user, 'branch', '') or '').strip().lower()
    if own and own == (branch.branch_name or '').strip().lower():
        return None
    return 'You can change payslip components only for your own branch.'


def _recompute_notice(branch, before, after):
    """When a branch's Salary Days Basis or LOP deduction changes: the open, already-computed
    payroll runs holding payslips of its employees. They keep the old basis
    until someone clicks Recompute (nothing is recomputed here); runs past the
    query window, paid or closed are locked and never change.
    Returns (message suffix, [{id, label}])."""
    from django.db.models import Q
    from apps.payroll.models import PayrollCycle
    if before == after:
        return '', []
    cycles = (PayrollCycle.objects
              .filter(status__in=(PayrollCycle.STATUS_ATTENDANCE_APPROVED, PayrollCycle.STATUS_PAYSLIPS_GENERATED))
              .filter(Q(branch=branch, payslips__isnull=False)
                      | Q(branch__isnull=True, payslips__employee__branch=branch.branch_name))
              .distinct().select_related('branch').order_by('cycle_start'))
    rows = [{'id': str(c.pk), 'label': f"{c.branch.branch_name if c.branch_id else 'All branches'} "
                                       f"{c.cycle_start:%d %b %Y} – {c.cycle_end:%d %b %Y}"} for c in cycles]
    if not rows:
        return ' New payroll computations will use it.', []
    return (' Open payroll runs already computed keep the previous basis until you Recompute them: '
            + '; '.join(r['label'] for r in rows) + '. Paid and closed payroll is not affected.'), rows


class BranchPayrollConfigListView(APIView):
    """List all branch payroll configs / create one for a branch."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view branch payroll configs.', http_status=403)

        configs = BranchPayrollConfig.objects.select_related(
            'branch', 'branch__state', 'salary_structure',
        ).order_by('branch__branch_name')
        serializer = BranchPayrollConfigSerializer(configs, many=True)
        return success('Branch payroll configs retrieved.', serializer.data)

    def post(self, request):
        if not _has_perm(request.user, 'payroll.create'):
            return error('Only HR admin can create branch payroll configs.', http_status=403)

        branch_id = request.data.get('branch')
        if BranchPayrollConfig.objects.filter(branch_id=branch_id).exists():
            return error('Payroll config for this branch already exists. Use PUT to update.')
        branch = Branch.objects.filter(pk=branch_id).first() if branch_id else None
        denied = payslip_components_denied(request.user, request.data, None, branch) if branch else None
        if denied:
            return error(denied, http_status=403)

        serializer = BranchPayrollConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        config = serializer.save()
        log_change(request, 'payroll_branch_config_created', config.pk, None, snapshot(config),
                   extra={'branch_name': config.branch.branch_name})
        notice, rows = _recompute_notice(config.branch, _calc_settings(None), _calc_settings(config))
        logger.info(
            'BranchPayrollConfig created for branch %s by %s',
            config.branch.branch_name, request.user.email,
        )
        return success('Branch config created.' + notice,
                       {**BranchPayrollConfigSerializer(config).data, 'recompute_cycles': rows}, http_status=201)


class BranchPayrollConfigDetailView(APIView):
    """Retrieve / update payroll config for a specific branch."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view branch payroll configs.', http_status=403)

        config = get_object_or_404(
            BranchPayrollConfig.objects.select_related('branch', 'branch__state', 'salary_structure'),
            pk=pk,
        )
        return success('Branch payroll config retrieved.', BranchPayrollConfigSerializer(config).data)

    def put(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can update branch payroll configs.', http_status=403)

        config = get_object_or_404(BranchPayrollConfig.objects.select_related('branch'), pk=pk)
        denied = payslip_components_denied(request.user, request.data, config.payslip_hidden, config.branch)
        if denied:
            return error(denied, http_status=403)
        before = snapshot(config)
        before_calc = _calc_settings(config)
        serializer = BranchPayrollConfigSerializer(config, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        serializer.save()
        log_change(request, 'payroll_branch_config_updated', config.pk, before, snapshot(config),
                   extra={'branch_name': config.branch.branch_name})
        logger.info(
            'BranchPayrollConfig for %s updated by %s',
            config.branch.branch_name, request.user.email,
        )
        notice, rows = _recompute_notice(config.branch, before_calc, _calc_settings(config))
        return success('Branch config updated.' + notice, {**serializer.data, 'recompute_cycles': rows})

    def delete(self, request, pk):
        if not _has_perm(request.user, 'payroll.delete'):
            return error('Only HR admin can remove branch payroll configs.', http_status=403)

        config = get_object_or_404(BranchPayrollConfig, pk=pk)
        branch_name = config.branch.branch_name
        notice, rows = _recompute_notice(config.branch, _calc_settings(config), _calc_settings(None))
        log_change(request, 'payroll_branch_config_removed', config.pk, snapshot(config), None,
                   extra={'branch_name': branch_name})
        config.delete()
        logger.info(
            'BranchPayrollConfig for %s removed by %s — reverting to system defaults',
            branch_name, request.user.email,
        )
        return success('Branch config removed. Branch will use system defaults.' + notice, {'recompute_cycles': rows})


class BranchPayrollConfigByBranchView(APIView):
    """GET payroll config by Branch ID."""

    permission_classes = [IsAuthenticated]

    def get(self, request, branch_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view branch payroll configs.', http_status=403)

        branch = get_object_or_404(Branch, pk=branch_pk)
        config = BranchPayrollConfig.objects.filter(branch=branch).select_related(
            'branch', 'branch__state', 'salary_structure',
        ).first()
        if config is None:
            return error('No payroll config exists for this branch yet.', http_status=404)
        return success('Branch payroll config retrieved.', BranchPayrollConfigSerializer(config).data)
