import logging

from django.db.models import Count, Sum, Q
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.responses import success, error
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from apps.branch.models import Branch
from apps.payroll.models import PayrollCycle, ManagerAttendanceApproval
from apps.payroll.serializers import PayrollCycleSerializer, ManagerAttendanceApprovalSerializer
from apps.payroll.services_payroll_approval import (
    approval_status, can_approve_l2, cycle_population, cycles_in_scope_q, is_configured, scope_cycles,
    visible_employee_ids,
)

logger = logging.getLogger(__name__)

HR_PERMISSION = 'payroll.edit'


def _is_manager(user):
    """True for users whose role has can_manage_team=True."""
    if not user or not user.role:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return bool(user.role.can_manage_team)


def _is_hr(user):
    return _has_perm(user, HR_PERMISSION)


def _resolve_user_branch(user):
    """Return the Branch object for a non-org-wide user's assigned branch, or None."""
    if not user.branch:
        return None
    return Branch.objects.filter(branch_name=user.branch, status=Branch.STATUS_ACTIVE).first()


def _can_view_approvals(user):
    return _is_manager(user) or _is_hr(user)


class AttendancePendingCyclesView(APIView):
    """Cycles awaiting attendance approval for the current user.

    Managers see cycles where their own ManagerAttendanceApproval row is still
    pending (approved_at=null). HR sees all attendance_pending cycles.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        pending = PayrollCycle.objects.filter(status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        # Cycles from an approval rule: where this user is a configured L1
        # approver (L1 still open) or an eligible L2 approver (L1 done). No
        # payroll permission is needed for these — approval rights are separate.
        ids = set(ManagerAttendanceApproval.objects.filter(
            manager=user, approved_at__isnull=True,
            cycle__status=PayrollCycle.STATUS_ATTENDANCE_PENDING,
            cycle__approval_config__isnull=False,
            cycle__attendance_approved_by_l1__isnull=True,
        ).values_list('cycle_id', flat=True))
        for c in pending.filter(approval_config__isnull=False, attendance_approved_by_l1__isnull=False,
                                attendance_approved_by_l2__isnull=True).select_related('branch'):
            if can_approve_l2(user, c):
                ids.add(c.pk)

        # Cycles without a rule: the original listing. Pure HR sees pending
        # cycles within their payroll access; managers those with their row.
        if _can_view_approvals(user):
            legacy = pending.filter(approval_config__isnull=True)
            if _is_hr(user) and not _is_manager(user):
                legacy = scope_cycles(user, legacy)
            else:
                legacy = legacy.filter(id__in=ManagerAttendanceApproval.objects.filter(
                    manager=user, approved_at__isnull=True,
                ).values_list('cycle_id', flat=True))
            ids |= set(legacy.values_list('pk', flat=True))
        elif not ids:
            return error('Access denied.', http_status=403)

        cycles = PayrollCycle.objects.filter(pk__in=ids).select_related(
            'created_by', 'attendance_approved_by_l1', 'attendance_approved_by_l2',
        ).order_by('-cycle_start')

        serializer = PayrollCycleSerializer(cycles, many=True)
        return success('Pending attendance approval cycles.', serializer.data)


class CycleAttendanceSummaryView(APIView):
    """Team attendance breakdown for a payroll cycle period.

    Managers see only their direct reportees.
    HR sees everyone.
    Also returns per-manager approval status for the cycle.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cycle = get_object_or_404(PayrollCycle.objects.select_related('branch'), pk=pk)
        # Whose attendance this user reviews on this cycle (None = everyone in it).
        visible = visible_employee_ids(request.user, cycle)
        if visible is not None and not visible:
            return error('Access denied.', http_status=403)

        from apps.attendance.models import AttendanceRecord
        from apps.payroll import services_attendance_gate as gate

        # Approvals are reset first when attendance changed after they were given.
        # Gap counts / the gate cover the payroll-eligible employees (snapshot).
        snap = gate.snapshot(cycle)
        gate.refresh(cycle, request, snap)

        # Only employees this payroll cycle covers (its branch), never other
        # branches' — and of those only the ones this user reviews.
        # (cycle_population is active employees, plus — under the new payroll
        # rules — those in their final month after an approved separation.)
        records = AttendanceRecord.objects.filter(
            date__range=[cycle.cycle_start, cycle.cycle_end],
            employee__in=cycle_population(cycle),
        ).select_related('employee')
        if visible is not None:
            records = records.filter(employee_id__in=visible)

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
            .order_by('employee__full_name')
        )

        # Per-manager approval rows for this cycle
        mgr_rows = ManagerAttendanceApproval.objects.filter(
            cycle=cycle,
        ).select_related('manager')
        mgr_serializer = ManagerAttendanceApprovalSerializer(mgr_rows, many=True)
        total_mgrs    = mgr_rows.count()
        approved_mgrs = mgr_rows.filter(approved_at__isnull=False).count()
        current_user_pending = mgr_rows.filter(
            manager=request.user, approved_at__isnull=True,
        ).exists() and not (is_configured(cycle) and cycle.attendance_approved_by_l1_id)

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
            # Rule details (mode, any/all, L2 approvers, blocked stages).
            'approval':                approval_status(cycle, request.user),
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

        # Missing / incomplete attendance, employee-wise (this user's reviewees),
        # and the cycle-wide gate: final approval and processing are blocked
        # while gaps exist without an override. Nothing is marked or deducted.
        gaps = snap['gaps'] if visible is None else [g for g in snap['gaps'] if g['employee_uuid'] in visible]

        return success('Attendance summary retrieved.', {'cycle': cycle_data, 'employees': employees,
                                                         'attendance_gaps': gaps,
                                                         'attendance_gate': gate.gate_status(cycle, snap, request.user)})


class CycleEmployeeDailyView(APIView):
    """Day-by-day attendance for one employee within a payroll cycle period."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk, employee_pk):
        cycle = get_object_or_404(PayrollCycle, pk=pk)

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

        # Only employees this cycle covers (its branch) whom this user reviews.
        visible = visible_employee_ids(request.user, cycle)
        if (not cycle_population(cycle).filter(pk=employee.pk).exists()
                or (visible is not None and str(employee.pk) not in visible)):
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


class AttendanceApprovalHistoryView(APIView):
    """Past attendance approvals (cycles no longer awaiting approval), newest
    first, paginated (?page, ?page_size). Only cycles the user took part in —
    an approval row, or the recorded L1/L2 approver — plus, for payroll
    administrators, the cycles within their payroll branch access."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        mine = (Q(manager_approvals__manager=user) | Q(attendance_approved_by_l1=user)
                | Q(attendance_approved_by_l2=user))
        if _is_hr(user):
            mine |= cycles_in_scope_q(user)
        ids = (PayrollCycle.objects.filter(mine)
               .exclude(status__in=[PayrollCycle.STATUS_DRAFT, PayrollCycle.STATUS_ATTENDANCE_PENDING])
               .values('pk').distinct())
        cycles = (PayrollCycle.objects.filter(pk__in=ids)
                  .select_related('branch', 'attendance_approved_by_l1', 'attendance_approved_by_l2')
                  .order_by('-cycle_start', '-created_at'))
        page_obj, paginator = paginate(cycles, request, default_page_size=10, max_page_size=50)
        my_rows = dict(ManagerAttendanceApproval.objects.filter(
            manager=user, cycle__in=[c.pk for c in page_obj.object_list],
        ).values_list('cycle_id', 'approved_at'))
        rows = [{
            'id':             str(c.pk),
            'cycle_start':    str(c.cycle_start),
            'cycle_end':      str(c.cycle_end),
            'pay_date':       str(c.pay_date),
            'status':         c.status,
            'status_label':   c.get_status_display(),
            'branch_name':    c.branch.branch_name if c.branch else 'Company-wide',
            'l1_approver':    c.attendance_approved_by_l1.full_name if c.attendance_approved_by_l1 else None,
            'l1_approved_at': c.attendance_l1_approved_at.isoformat() if c.attendance_l1_approved_at else None,
            'l2_approver':    c.attendance_approved_by_l2.full_name if c.attendance_approved_by_l2 else None,
            'l2_approved_at': c.attendance_l2_approved_at.isoformat() if c.attendance_l2_approved_at else None,
            'my_approved_at': my_rows[c.pk].isoformat() if my_rows.get(c.pk) else None,
        } for c in page_obj.object_list]
        return success('Attendance approval history.', paginated_data(paginator, page_obj, rows))


class SendPayrollReminderView(APIView):
    """POST — Send Payroll Reminder for the cycle: emails / notifies the cycle's
    employees about their missing attendance, missing punches and open requests, and
    the approvers about requests waiting for them (services_prepay_reminder). Anyone
    already reminded for this payroll period today is skipped. Same access as the
    attendance override: payroll.edit within the user's payroll branches."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from apps.payroll import services_attendance_gate as gate
        from apps.payroll import services_prepay_reminder as reminder
        cycle = get_object_or_404(PayrollCycle.objects.select_related('branch'), pk=pk)
        if not gate.can_override(request.user, cycle):
            return error('Only HR or System Admin users with payroll access to this branch can send reminders.',
                         http_status=403)
        if cycle.status not in gate.REMINDER_STATUSES:
            return error('Reminders can be sent only before payroll is processed.')
        result = reminder.send([cycle], cycle.cycle_start, cycle.cycle_end, source='manual', actor=request.user)
        if not result['recipients']:
            msg = ('Everyone with something to complete was already reminded today.' if result['already_reminded']
                   else 'Nothing to remind: no missing attendance, missing punches or pending requests.')
        else:
            msg = (f"Reminder sent to {result['employees']} employee(s) and {result['approvers']} approver(s)."
                   + (f" {result['already_reminded']} already reminded today." if result['already_reminded'] else ''))
        return success(msg, result)


class AttendanceOverrideView(APIView):
    """POST {"reason": "..."} — an authorised HR / System Admin user (payroll.edit
    within their payroll branch access) lets final attendance approval and
    payroll processing proceed despite missing / incomplete attendance. The
    reason, the user, the time and the gap counts (overall and per employee)
    are kept in the audit history. Attendance itself is not changed: nothing is
    marked absent and no LOP is applied. The override lapses when attendance
    changes (the approvals are then reset too)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from apps.payroll import services_attendance_gate as gate
        cycle = get_object_or_404(PayrollCycle.objects.select_related('branch'), pk=pk)
        if not gate.can_override(request.user, cycle):
            return error('Only HR or System Admin users with payroll access to this branch can override.',
                         http_status=403)
        reason = str(request.data.get('reason') or '').strip()
        if len(reason) < gate.MIN_REASON_LENGTH:
            return error(f'A reason of at least {gate.MIN_REASON_LENGTH} characters is required.',
                         data={'reason': ['Required.']})
        snap = gate.snapshot(cycle)
        gate.refresh(cycle, request, snap)
        if cycle.status not in gate.OVERRIDE_STATUSES:
            return error('Attendance can no longer be overridden for this cycle.')
        if not (snap['gaps'] or snap.get('pending')):
            return error('There is no missing or incomplete attendance, or pending correction request, to override.')
        if gate.current_override(cycle, snap['fingerprint'], snap['totals']) is not None:
            return error('An override is already recorded for the current attendance.')
        gate.record_override(cycle, request.user, reason, snap, request)
        logger.info('Cycle %s: attendance override by %s (%s)', cycle.pk, request.user.email, snap['totals'])
        return success('Override recorded. Final approval and payroll processing can proceed.',
                       gate.gate_status(cycle, snap, request.user))

