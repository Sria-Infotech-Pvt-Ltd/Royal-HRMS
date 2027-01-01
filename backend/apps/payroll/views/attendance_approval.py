from core.employee_order import employee_id_order
from core.access import can_manage_team, daily_reports, is_direct_report
import logging

from django.db.models import Count, Exists, OuterRef, Sum, Q
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.responses import success, error
from core.permissions import has_perm as _has_perm
from apps.branch.models import Branch
from apps.payroll.models import PayrollCycle, ManagerAttendanceApproval
from apps.payroll.serializers import PayrollCycleSerializer, ManagerAttendanceApprovalSerializer

logger = logging.getLogger(__name__)

HR_PERMISSION = 'payroll.edit'


def _is_manager(user):
    """True for users whose seat manages a team."""
    if not user:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return can_manage_team(user)


def _is_hr(user):
    return _has_perm(user, HR_PERMISSION)


def _resolve_user_branch(user):
    """Return the Branch object for a non-org-wide user's assigned branch, or None."""
    if not user.branch:
        return None
    return Branch.objects.filter(branch_name=user.branch, status=Branch.STATUS_ACTIVE).first()


def _can_view_approvals(user):
    return _is_manager(user) or _is_hr(user)


def _is_assigned_to(user, cycle) -> bool:
    """True when the cycle has a sign-off row for this user. Rows are created for every reporting manager of a payroll-eligible
    employee (_cycle_attendance_managers), whether or not their seat is a team-manager seat, and the cycle waits on each of them
    — so the row itself is what lets them open the cycle and approve (AttendanceApprovalView already accepts it). Without this a
    reporting manager on a seat without can_manage_team was emailed every day and shown nothing to approve."""
    return ManagerAttendanceApproval.objects.filter(cycle=cycle, manager=user).exists()


class AttendancePendingCyclesView(APIView):
    """Cycles awaiting attendance approval for the current user.

    Anyone sees the cycles where their own ManagerAttendanceApproval row is
    still pending (approved_at=null) — an empty list when they have none. HR (anyone with payroll.edit,
    including a superuser via has_perm's bypass) always sees every
    attendance_pending cycle in their scope — this is what lets HR/Admin
    approve a cycle directly when no manager has team-lead rights configured
    at all (ManagerAttendanceApproval has zero rows for it), since nobody
    would otherwise ever have a row assigning them as its approver. Before
    this fix, a superuser/Admin who ALSO satisfied _is_manager (every
    superuser does) was routed into the manager-only branch below and saw
    nothing, even though they were the only person who could ever act on it.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        # Only the caller's own assignments, so this is safe for everyone; the Approvals page uses it to decide whether a
        # reporting manager without a team-manager seat gets the Attendance Approval tab. Same rows the sign-off emails go to.
        from apps.payroll.signoff import awaits_signoff_from, holds_signoff_permission, pending_signoffs
        own_cycle_ids: set = set(pending_signoffs().filter(manager=user).values_list('cycle_id', flat=True))
        cycle_ids: set = set(own_cycle_ids)
        is_hr = _is_hr(user)
        # Branch HR holding only payroll.attendance_signoff: the pending cycles of their own branch, never another's.
        branch_signoff_ids: set = set()

        if not is_hr and holds_signoff_permission(user):
            branch_obj = _resolve_user_branch(user)
            if branch_obj is not None:
                branch_signoff_ids = set(PayrollCycle.objects.filter(
                    status=PayrollCycle.STATUS_ATTENDANCE_PENDING, branch=branch_obj,
                ).values_list('id', flat=True))
                cycle_ids |= branch_signoff_ids

        if is_hr:
            hr_cycles = PayrollCycle.objects.filter(
                status=PayrollCycle.STATUS_ATTENDANCE_PENDING,
            )
            if not _has_perm(user, 'settings.edit'):
                branch_obj = _resolve_user_branch(user)
                if branch_obj is None:
                    if not cycle_ids:
                        return error(
                            'Your account is not assigned to a branch. Contact an administrator.',
                            http_status=400,
                        )
                    hr_cycles = hr_cycles.none()
                else:
                    hr_cycles = hr_cycles.filter(branch=branch_obj)
            cycle_ids |= set(hr_cycles.values_list('id', flat=True))

        cycles = list(PayrollCycle.objects.filter(
            id__in=cycle_ids,
            status=PayrollCycle.STATUS_ATTENDANCE_PENDING,
        ).annotate(
            has_manager_rows=Exists(ManagerAttendanceApproval.objects.filter(cycle=OuterRef('pk'))),
        ).select_related(
            'created_by', 'attendance_approved_by_l1', 'attendance_approved_by_l2',
        ).order_by('-cycle_start'))

        rows = PayrollCycleSerializer(cycles, many=True).data
        for row, cycle in zip(rows, cycles):
            # Lets the My Approvals overview count what needs this person now, not just what they can see: HR sees every cycle in
            # scope, most of them still waiting on managers.
            row['awaits_me'] = awaits_signoff_from(
                cycle, has_open_own_row=cycle.id in own_cycle_ids, is_hr=is_hr or cycle.id in branch_signoff_ids,
                has_manager_rows=cycle.has_manager_rows, l2_only=not is_hr,
            )
        return success('Pending attendance approval cycles.', rows)


class CycleAttendanceSummaryView(APIView):
    """Team attendance breakdown for a payroll cycle period.

    Managers (and anyone assigned a sign-off row on this cycle) see only their direct reportees.
    HR sees everyone.
    Also returns per-manager approval status for the cycle.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        from apps.payroll.signoff import signs_as_branch_hr

        cycle = get_object_or_404(PayrollCycle, pk=pk)
        as_branch_hr = signs_as_branch_hr(request.user, cycle)
        if not (_can_view_approvals(request.user) or _is_assigned_to(request.user, cycle) or as_branch_hr):
            return error('Access denied.', http_status=403)

        from apps.attendance.models import AttendanceRecord

        records = AttendanceRecord.objects.filter(
            date__range=[cycle.cycle_start, cycle.cycle_end],
            employee__is_active=True, employee__login_disabled=False,
        ).select_related('employee')

        if as_branch_hr:
            # Branch HR signs off the whole branch, so they see its people, and only them.
            records = records.filter(employee__branch=cycle.branch.branch_name)
        elif not _is_hr(request.user):
            # Always scope to direct reportees — a manager with no reportees
            # configured must see an empty table, never every employee.
            records = records.filter(daily_reports(request.user, 'employee__'))

        summary = (
            records
            .values(
                'employee__id',
                'employee__employee_id',
                'employee__full_name',
                'employee__department',
                'employee__designation',
            )
            .annotate(
                present_days    = Count('id', filter=Q(status='present')),
                late_days       = Count('id', filter=Q(status='late')),
                half_days       = Count('id', filter=Q(status='half_day')),
                absent_days     = Count('id', filter=Q(status='absent')),
                incomplete_days = Count('id', filter=Q(status='incomplete')),
                on_leave_days   = Count('id', filter=Q(status='on_leave')),
                weekly_off_days = Count('id', filter=Q(status='weekly_off')),
                holiday_days    = Count('id', filter=Q(status='holiday')),
                total_minutes   = Sum('total_working_minutes'),
            )
            .order_by(*employee_id_order('employee'))
        )

        # Per-manager approval rows for this cycle
        mgr_rows = ManagerAttendanceApproval.objects.filter(
            cycle=cycle,
        ).select_related('manager', 'approved_on_behalf_by')
        mgr_serializer = ManagerAttendanceApprovalSerializer(mgr_rows, many=True)
        total_mgrs    = mgr_rows.count()
        approved_mgrs = mgr_rows.filter(approved_at__isnull=False).count()
        current_user_pending = mgr_rows.filter(
            manager=request.user, approved_at__isnull=True,
        ).exists()
        from apps.payroll.attendance_override import override_available
        from apps.payroll.signoff import approval_reason_required

        cycle_data = {
            'id':                  str(cycle.id),
            'cycle_start':         str(cycle.cycle_start),
            'cycle_end':           str(cycle.cycle_end),
            'pay_date':            str(cycle.pay_date),
            'status':              cycle.status,
            # Legacy single-approver fields (set only when L1 is fully complete)
            'l1_approver':         cycle.attendance_approved_by_l1.full_name if cycle.attendance_approved_by_l1 else None,
            'l2_approver':         cycle.attendance_approved_by_l2.full_name if cycle.attendance_approved_by_l2 else None,
            'l1_approved_at':      str(cycle.attendance_l1_approved_at) if cycle.attendance_l1_approved_at else None,
            'l2_approved_at':      str(cycle.attendance_l2_approved_at) if cycle.attendance_l2_approved_at else None,
            'hr_self_approved_at': str(cycle.hr_self_approved_at) if cycle.hr_self_approved_at else None,
            # Per-manager breakdown
            'manager_approvals':       mgr_serializer.data,
            'mgr_approved_count':      approved_mgrs,
            'mgr_total_count':         total_mgrs,
            'mgr_all_approved':        total_mgrs > 0 and approved_mgrs == total_mgrs,
            'current_user_pending':    current_user_pending,
            # A super admin may close L1 for the managers still to sign (their own open row, if any, comes first).
            'l1_override_available':   not current_user_pending and override_available(request.user, cycle),
            # A super admin's approval needs a reason at either level (signoff.approval_reason_required).
            'reason_required':         approval_reason_required(request.user),
        }

        employees = [
            {
                'employee_id':     row['employee__employee_id'],
                'employee_uuid':   str(row['employee__id']),
                'full_name':       row['employee__full_name'],
                'department':      row['employee__department'] or '—',
                'designation':     row['employee__designation'] or '—',
                'present_days':    row['present_days'],
                'late_days':       row['late_days'],
                'half_days':       row['half_days'],
                'absent_days':     row['absent_days'],
                'incomplete_days': row['incomplete_days'],
                'on_leave_days':   row['on_leave_days'],
                'lop_days':        (row['absent_days'] or 0) + (row['incomplete_days'] or 0),
                'working_hours':   round((row['total_minutes'] or 0) / 60, 1),
            }
            for row in summary
        ]

        return success('Attendance summary retrieved.', {'cycle': cycle_data, 'employees': employees})


class CycleEmployeeDailyView(APIView):
    """Day-by-day attendance for one employee within a payroll cycle period."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk, employee_pk):
        from apps.payroll.signoff import signs_as_branch_hr

        cycle = get_object_or_404(PayrollCycle, pk=pk)
        as_branch_hr = signs_as_branch_hr(request.user, cycle)
        if not (_can_view_approvals(request.user) or _is_assigned_to(request.user, cycle) or as_branch_hr):
            return error('Access denied.', http_status=403)

        import uuid as _uuid_mod
        from django.contrib.auth import get_user_model
        UserModel = get_user_model()
        try:
            _uuid_mod.UUID(str(employee_pk))
            employee = UserModel.objects.filter(pk=employee_pk, is_active=True).first()
        except (ValueError, AttributeError):
            employee = UserModel.objects.filter(employee_id=employee_pk, is_active=True).first()

        if not employee:
            return error('Employee not found.', http_status=404)

        # Branch HR can drill into anyone in the cycle's branch; managers (and assigned sign-off holders) only their direct reportees
        if as_branch_hr:
            if (employee.branch or '').strip() != cycle.branch.branch_name:
                return error('Access denied.', http_status=403)
        elif not _is_hr(request.user):
            if not is_direct_report(request.user, employee):
                return error('Access denied.', http_status=403)

        from apps.attendance.models import AttendanceRecord
        from datetime import timedelta

        record_map = {
            r.date: r
            for r in AttendanceRecord.objects.filter(
                employee=employee,
                date__gte=cycle.cycle_start,
                date__lte=cycle.cycle_end,
            )
        }

        STATUS_LABELS = {
            'present':    'Present',
            'late':       'Late Arrival',
            'half_day':   'Half Day',
            'on_leave':   'On Leave',
            'weekly_off': 'Week Off',
            'holiday':    'Holiday',
            'absent':     'Absent',
            'incomplete': 'Incomplete',
        }

        days = []
        current = cycle.cycle_start
        while current <= cycle.cycle_end:
            rec = record_map.get(current)
            status = rec.status if rec else 'no_record'
            minutes = (rec.total_working_minutes or 0) if rec else 0
            days.append({
                'date':          current.isoformat(),
                'day':           current.strftime('%a'),
                'status':        status,
                'status_label':  STATUS_LABELS.get(status, 'No Record'),
                'working_hours': round(minutes / 60, 1),
                'is_flagged':    status in ('absent', 'incomplete'),
            })
            current += timedelta(days=1)

        return success('Daily attendance retrieved.', {
            'employee_id': employee.employee_id,
            'full_name':   employee.full_name,
            'days':        days,
        })
