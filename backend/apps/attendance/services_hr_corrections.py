"""
HR Attendance Correction Management services.

Handles submitting, listing, and approving/rejecting missed-punch correction
requests through a two-stage L1 (reporting manager) → L2 (HR) approval chain
— the same ApprovalWorkflowRule / EmployeeApprovalOverride mechanism used by
leave requests (workflow_type='attendance_correction'), so routing is
configurable from Settings → Approval Rules instead of hardcoded.

Approval creates the missing AttendancePunch(es) and reprocesses the day —
but only once the request reaches its FINAL approval (L1 approval with no
L2 configured, or L2 approval) — which changes the AttendanceRecord from
STATUS_INCOMPLETE → present/late and removes the employee from the
Un-Punches list automatically.

Late-arrival justifications (kind=late_justification) share this chain,
queue and review endpoint. Their final approval never creates punches — it
marks the day "Late (Excused)" (services_late_justification.mark_excused).
Rejecting one, or asking for a resubmission, needs a reason.
"""
from __future__ import annotations

import datetime
import logging
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.permissions import has_perm as _has_perm

from apps.attendance.models import AttendanceCorrection, AttendancePunch

logger = logging.getLogger(__name__)
User = get_user_model()

_IST = ZoneInfo('Asia/Kolkata')


# ── Approval chain resolution ──────────────────────────────────────────────────

def _user_branch(user) -> str:
    return (getattr(user, 'branch', '') or '').strip()


def _resolve_approval_chain(employee):
    """Return (l1_approver, l2_approver) for an attendance correction
    request. See apps.accounts.services_approval for the shared
    implementation — also used by leave and work-from-home requests."""
    from apps.accounts.models import ApprovalWorkflowRule
    from apps.accounts.services_approval import resolve_approval_chain
    return resolve_approval_chain(employee, ApprovalWorkflowRule.WORKFLOW_ATTENDANCE_CORRECTION)



def _is_branch_admin(user) -> bool:
    return bool(user.role and getattr(user.role, 'can_manage_branch', False))


def _branch_admin_covers(user, employee) -> bool:
    branch = _user_branch(user)
    if not branch:
        return True
    return (getattr(employee, 'branch', '') or '').strip() == branch


def _can_hr_access_request(hr_user, correction: AttendanceCorrection) -> bool:
    """
    True when hr_user is the request's specifically assigned HR (l2_approver), or —
    for requests with no HR assigned at all — hr_user shares the employee's branch
    (or has no branch restriction). Mirrors leave.py's _can_hr_access_request: a
    branch can have several HR users, but each should only reach requests for
    their own assigned employees.

    branch_admin bypasses the assignment check — unconditional access to every
    request in their own branch.
    """
    if _is_branch_admin(hr_user):
        return _branch_admin_covers(hr_user, correction.employee)
    if correction.l2_approver_id:
        return correction.l2_approver_id == hr_user.id
    branch = _user_branch(hr_user)
    if not branch:
        return True
    return (getattr(correction.employee, 'branch', '') or '').strip() == branch


def _can_approve_at_stage(user, correction: AttendanceCorrection, stage: str, acts=None) -> bool:
    """
    Mirrors leave.py's _can_approve_at_stage — enforces that only the
    designated approver for the current stage may act, so permission alone
    cannot let someone jump the queue or act at the wrong stage.

    `acts` — optional apps.approvals.services.acts_for_checker(user, 'attendance')
    shared by every row of one list (same answers as acts_for, fewer queries).
    """
    if _has_perm(user, 'settings.edit'):
        return True
    if _is_branch_admin(user):
        return _branch_admin_covers(user, correction.employee)
    # Delegate of this stage's approver, or the request was escalated to this user.
    if acts is not None:
        if acts(correction, stage):
            return True
    else:
        from apps.approvals.services import acts_for
        if acts_for(user, correction, stage, 'attendance'):
            return True

    if stage == 'l1':
        if correction.l1_approver_id:
            return correction.l1_approver_id == user.id
        return False

    if stage == 'l2':
        if correction.l2_approver_id:
            return correction.l2_approver_id == user.id
        # Unassigned HR stage: HR staff only — never an ordinary employee who
        # merely holds attendance.create for their own requests.
        from apps.attendance.access import is_attendance_staff
        return (_has_perm(user, 'attendance.create') and is_attendance_staff(user)
                and _can_hr_access_request(user, correction))

    return False


def _approval_scope_filter(user) -> Q:
    """
    Scope filter for who may see which correction requests in the review queue.
    can_manage_team   → requests where they are the designated L1 approver.
    attendance.create → requests where they are the designated l2_approver (the
                        employee's specifically assigned HR), plus — for
                        non-manager approvers only — orphaned requests (no HR
                        assigned) in their branch as a fallback. A branch can
                        have several HR users — each only reaches the
                        employees actually assigned to them.
    settings.edit     → all requests (admin override).

    can_manage_team and attendance.create are NOT mutually exclusive: the
    manager role also holds attendance.create (required to pass the
    approve-action's permission gate at L1). Checking attendance.create first
    would always route a manager into the L2/HR branch, hiding their L1 queue
    entirely — mirrors the identical fix in hrms/views/leave.py's
    _approval_scope_filter. Both scopes are combined via OR instead of
    short-circuited; the branch-wide orphan fallback is withheld from
    managers so attendance.create alone doesn't turn them into a shadow
    branch-wide HR queue.
    """
    if _has_perm(user, 'settings.edit'):
        return Q()

    if _is_branch_admin(user):
        branch = _user_branch(user)
        return Q(employee__branch=branch) if branch else Q()

    is_manager = bool(user.role and user.role.can_manage_team)
    scope = Q(l1_approver=user) if is_manager else None

    if _has_perm(user, 'attendance.create'):
        from apps.attendance.access import is_attendance_staff
        l2_scope = Q(l2_approver=user)
        # The branch-wide fallback (requests with no HR assigned) is for HR
        # staff — not ordinary employees who hold attendance.create.
        if not is_manager and is_attendance_staff(user):
            branch = _user_branch(user)
            orphaned = Q(l2_approver__isnull=True)
            if branch:
                orphaned &= Q(employee__branch=branch)
            l2_scope |= orphaned
        scope = (scope | l2_scope) if scope is not None else l2_scope

    # Requests delegated to or escalated to this user.
    from apps.approvals.services import scope_q
    extra = scope_q(user, 'attendance')
    return (scope | extra) if scope is not None else extra


def _filter_status(qs, status_filter: str):
    """'closed' = late requests closed by the system (stored as rejected, no
    reviewer); 'rejected' leaves those out so they never count as rejections."""
    if not status_filter:
        return qs
    from apps.attendance.services_late_justification import CLOSED, closed_q
    if status_filter == CLOSED:
        return qs.filter(closed_q())
    qs = qs.filter(status=status_filter)
    if status_filter == AttendanceCorrection.STATUS_REJECTED:
        qs = qs.exclude(closed_q())
    return qs


# ── Public API ─────────────────────────────────────────────────────────────────

def submit_correction(
    employee,
    date: datetime.date,
    punch_type: str,
    requested_in_time,
    requested_out_time,
    reason: str,
    notes: str,
) -> AttendanceCorrection:
    """
    Create a correction request, resolving and stamping its L1/L2 approval
    chain at submission time (mirrors LeaveRequest creation).

    Managers skip L1 — their own correction routes directly to HR (L2), same
    escalation rule leave requests use. Also escalates to L2 when the
    employee has no reporting manager set, so the request is never orphaned.
    """
    # No requests for dates inside Paid / Closed payroll (services_payroll_lock).
    from apps.attendance.services_payroll_lock import assert_unlocked
    assert_unlocked(employee, date)

    l1, l2 = _resolve_approval_chain(employee)

    if (employee.role and employee.role.can_manage_team) or l1 is None:
        initial_status = AttendanceCorrection.STATUS_L2_PENDING
        l1_approver    = None
        l2_approver    = l2
    else:
        initial_status = AttendanceCorrection.STATUS_PENDING
        l1_approver    = l1
        l2_approver    = l2

    return AttendanceCorrection.objects.create(
        employee=employee,
        date=date,
        punch_type=punch_type,
        requested_in_time=requested_in_time,
        requested_out_time=requested_out_time,
        reason=reason,
        notes=notes,
        status=initial_status,
        created_by=employee,
        l1_approver=l1_approver,
        l2_approver=l2_approver,
    )


def _corrections_queryset(user, branch, department, status_filter, kind, missing_proof):
    employee_qs = User.objects.filter(is_active=True)
    if branch:
        employee_qs = employee_qs.filter(branch=branch)
    if department:
        employee_qs = employee_qs.filter(department=department)

    qs = (
        AttendanceCorrection.objects
        .filter(_approval_scope_filter(user))
        .filter(employee__in=employee_qs)
        .select_related(*_ROW_RELATED)
        .order_by('-created_at')
    )
    qs = _filter_status(qs, status_filter)
    if kind:
        qs = qs.filter(kind=kind)
    if missing_proof:
        qs = qs.filter(kind=AttendanceCorrection.KIND_LATE).filter(
            Q(supporting_document__isnull=True) | Q(supporting_document=''))
    return qs


def list_corrections(
    user,
    branch: str = '',
    department: str = '',
    status_filter: str = '',
    kind: str = '',
    missing_proof: bool = False,
    lazy: bool = False,
):
    """
    Return correction requests visible to `user`, newest first.

    status_filter: 'pending' | 'l2_pending' | 'approved' | 'rejected' | 'resubmit' | '' (all)
    kind:          'punch' | 'late_justification' | '' (all)
    missing_proof: late justifications without an uploaded proof
    lazy:          return a CorrectionRows sequence (rows built only for the
                   slice a paginator asks for) instead of a list of every row
    """
    qs = _corrections_queryset(user, branch, department, status_filter, kind, missing_proof)
    if lazy:
        return CorrectionRows(qs, user=user)
    return _build_rows(list(qs), user=user)


def list_my_corrections(
    employee,
    status_filter: str = '',
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
    kind: str = '',
    lazy: bool = False,
):
    """
    Return `employee`'s own correction requests, newest first — for the
    employee-facing "My Corrections" screen (as opposed to list_corrections()
    above, which is scoped to what a manager/HR reviewer is allowed to act on).

    status_filter: 'pending' | 'l2_pending' | 'approved' | 'rejected' | '' (all)
    lazy:          see list_corrections()
    """
    qs = (
        AttendanceCorrection.objects
        .filter(employee=employee)
        .select_related(*_ROW_RELATED)
        .order_by('-created_at')
    )
    qs = _filter_status(qs, status_filter)
    if date_from:
        qs = qs.filter(date__gte=date_from)
    if date_to:
        qs = qs.filter(date__lte=date_to)
    if kind:
        qs = qs.filter(kind=kind)

    if lazy:
        return CorrectionRows(qs, viewer=employee)
    return _build_rows(list(qs), viewer=employee)


class CorrectionRows:
    """
    The rows of a correction queryset, built only for the slice that is asked
    for — the list endpoints hand this to the paginator, so only the requested
    page is built (instead of every matching request, then sliced).

    Length and order are the queryset's own: its ids are read once, in the
    queryset's order, and a slice builds exactly those requests in that order.
    """

    def __init__(self, qs, user=None, viewer=None):
        self._qs = qs
        self._user = user
        self._viewer = viewer
        self._pks = None

    def _ids(self) -> list:
        if self._pks is None:
            self._pks = list(self._qs.values_list('pk', flat=True))
        return self._pks

    def __len__(self) -> int:
        return len(self._ids())

    def __getitem__(self, index):
        if not isinstance(index, slice):
            position = range(len(self))[index]
            return self[position:position + 1][0]
        pks = self._ids()[index]
        by_pk = AttendanceCorrection.objects.select_related(*_ROW_RELATED).in_bulk(pks)
        # A request removed between the two queries is simply left out.
        return _build_rows([by_pk[pk] for pk in pks if pk in by_pk], user=self._user, viewer=self._viewer)


def approve_correction(correction_id: str, actioning_user, remarks: str = '') -> dict:
    """Approve a correction at whichever stage it currently sits at."""
    return _act_on_correction(correction_id, actioning_user, approve=True, remarks=remarks)


def reject_correction(correction_id: str, actioning_user, remarks: str = '') -> dict:
    """Reject a correction at whichever stage it currently sits at."""
    return _act_on_correction(correction_id, actioning_user, approve=False, remarks=remarks)


def request_resubmission(correction_id: str, actioning_user, remarks: str = '') -> dict:
    """Late justifications only: send back to the employee (reason required)."""
    return _act_on_correction(correction_id, actioning_user, approve=False, remarks=remarks, resubmit=True)


# ── Private helpers ────────────────────────────────────────────────────────────

def _act_on_correction(correction_id: str, actioning_user, *, approve: bool, remarks: str = '',
                       resubmit: bool = False) -> dict:
    from apps.attendance.services_attendance import AttendanceProcessorService
    from apps.attendance import services_late_justification as late

    remarks = (remarks or '').strip()
    with transaction.atomic():
        correction = _get_actionable(correction_id)
        is_late = correction.kind == AttendanceCorrection.KIND_LATE
        if resubmit and not is_late:
            raise ValueError('Only late-arrival justifications can be sent back for resubmission.')
        if is_late and not approve and not remarks:
            raise late.LateJustificationError(
                'Give a reason — it is shown to the employee.', 'remarks')

        if correction.status == AttendanceCorrection.STATUS_PENDING:
            stage = 'l1'
        elif correction.status == AttendanceCorrection.STATUS_L2_PENDING:
            stage = 'l2'
        else:
            raise ValueError('Correction not found or already reviewed.')

        if not _can_approve_at_stage(actioning_user, correction, stage):
            raise PermissionError(
                f'You are not authorised to act on this request at the {stage.upper()} stage.'
            )
        if approve:
            # Approving would change attendance (punches / late excused) — not
            # once payroll is Published, Paid or Closed. Rejecting stays possible.
            from apps.attendance.services_payroll_lock import assert_unlocked
            assert_unlocked(correction.employee, correction.date)

        now = timezone.now()
        stage_status = (AttendanceCorrection.STAGE_APPROVED if approve
                        else AttendanceCorrection.STAGE_RESUBMIT if resubmit else AttendanceCorrection.STAGE_REJECTED)
        is_final = False

        if stage == 'l1':
            correction.l1_approver    = actioning_user
            correction.l1_status      = stage_status
            correction.l1_remarks     = remarks
            correction.l1_actioned_at = now
            if not approve:
                correction.status = AttendanceCorrection.STATUS_REJECTED
                is_final = True
            elif correction.l2_approver_id:
                correction.status = AttendanceCorrection.STATUS_L2_PENDING
            else:
                correction.status = AttendanceCorrection.STATUS_APPROVED
                is_final = True
        else:  # l2
            correction.l2_approver    = actioning_user
            correction.l2_status      = stage_status
            correction.l2_remarks     = remarks
            correction.l2_actioned_at = now
            correction.status = AttendanceCorrection.STATUS_APPROVED if approve else AttendanceCorrection.STATUS_REJECTED
            is_final = True

        if resubmit:
            # Not a final decision: the employee may resubmit the same request.
            correction.status = AttendanceCorrection.STATUS_RESUBMIT
            correction.resubmission_requested_at = now
            is_final = False

        if is_final:
            correction.reviewed_by = actioning_user
            correction.reviewed_at = now

            if approve and is_late:
                late.mark_excused(correction, actioning_user)      # no punches created or changed
            elif approve:
                if correction.punch_type in (AttendanceCorrection.PUNCH_IN, AttendanceCorrection.PUNCH_BOTH):
                    _training_block_override(correction, actioning_user, remarks)
                    _create_punch(
                        correction.employee, correction.date,
                        correction.requested_in_time, AttendancePunch.PUNCH_IN,
                    )
                if correction.punch_type in (AttendanceCorrection.PUNCH_OUT, AttendanceCorrection.PUNCH_BOTH):
                    _create_punch(
                        correction.employee, correction.date,
                        correction.requested_out_time, AttendancePunch.PUNCH_OUT,
                    )
                AttendanceProcessorService.process_day(correction.employee, correction.date)

        correction.save()
        if is_late:
            late.audit_review(correction, actioning_user, stage=stage,
                              decision='approve' if approve else 'resubmit' if resubmit else 'reject', remarks=remarks)
        else:
            _write_correction_audit(correction, actioning_user, stage=stage, approved=approve)
        logger.info(
            'Correction %s %s at %s stage by %s (employee=%s date=%s)',
            correction.pk, stage_status, stage, actioning_user.pk, correction.employee_id, correction.date,
        )

    return _build_row(correction, actioning_user)


class TrainingBlockOverrideError(ValueError):
    """Approval refused: the date was blocked by overdue training (HR override needed)."""


def _training_block_override(correction: AttendanceCorrection, actioning_user, remarks: str) -> None:
    """A clock-in correction for a date the employee's clock-in was blocked by overdue
    mandatory training: only HR may approve it, with remarks, as an audited override."""
    from apps.attendance.access import can_manage_attendance
    from apps.training.services import blocked_courses_on, log_override
    titles = blocked_courses_on(correction.employee, correction.date)
    if not titles:
        return
    blocked = (f"Clock-in was blocked on {correction.date:%d %b %Y} because mandatory training was overdue "
               f"({', '.join(titles)}).")
    if not can_manage_attendance(actioning_user):
        raise TrainingBlockOverrideError(f'{blocked} Only HR can approve this correction, as an override with remarks.')
    if not remarks:
        raise TrainingBlockOverrideError(f'{blocked} Enter remarks to approve this correction as an HR override.')
    log_override(actioning_user, correction.employee, correction.date, remarks, titles, 'correction_approval')


def _get_actionable(correction_id: str) -> AttendanceCorrection:
    # Row lock (callers are inside transaction.atomic): a second approver acting
    # at the same moment waits, then finds the request already decided.
    try:
        return AttendanceCorrection.objects.select_for_update(of=('self',)).select_related(
            'employee', 'l1_approver', 'l2_approver').get(
            id=correction_id,
            status__in=[AttendanceCorrection.STATUS_PENDING, AttendanceCorrection.STATUS_L2_PENDING],
        )
    except AttendanceCorrection.DoesNotExist:
        raise ValueError('Correction not found or already reviewed.')


def _create_punch(
    employee,
    date: datetime.date,
    punch_time: datetime.time,
    punch_type: str,
) -> None:
    """Create a regularization punch. Skips silently if an identical one already exists."""
    punched_at = datetime.datetime.combine(date, punch_time).replace(tzinfo=_IST)
    AttendancePunch.objects.get_or_create(
        employee=employee,
        punched_at=punched_at,
        punch_type=punch_type,
        defaults={
            'source':          AttendancePunch.SOURCE_MANUAL,
            'attendance_mode': AttendancePunch.MODE_OFFICE,
        },
    )


def _write_correction_audit(correction: AttendanceCorrection, actioning_user, *, stage: str, approved: bool) -> None:
    """Write CORRECTION_APPROVED or CORRECTION_REJECTED audit entry."""
    from apps.attendance.models import AttendanceAuditLog, AttendanceRecord
    from apps.attendance.services_audit_log import write_audit_log

    record = AttendanceRecord.objects.filter(
        employee=correction.employee, date=correction.date,
    ).first()

    stage_label = 'Manager' if stage == 'l1' else 'HR'
    if approved:
        parts = []
        if correction.requested_in_time:
            parts.append(f'IN {correction.requested_in_time.strftime("%H:%M")}')
        if correction.requested_out_time:
            parts.append(f'OUT {correction.requested_out_time.strftime("%H:%M")}')
        new_value = ', '.join(parts) if parts else ''
        event  = AttendanceAuditLog.EVENT_CORRECTION_APPROVED
        action = f'Attendance correction approved by {stage_label}'
    else:
        new_value = ''
        event  = AttendanceAuditLog.EVENT_CORRECTION_REJECTED
        action = f'Attendance correction rejected by {stage_label}'

    write_audit_log(
        employee=correction.employee,
        date=correction.date,
        event=event,
        performed_by=actioning_user,
        record=record,
        new_value=new_value,
        action=action,
    )


_ROW_RELATED = ('employee', 'reviewed_by', 'l1_approver', 'l2_approver')
_RECORD_FIELDS = ('date', 'first_punch_in', 'last_punch_out', 'is_late', 'late_excused', 'status')
_LOOKUP = object()     # _build_row: "not preloaded — query it here"


def _build_rows(corrections: list, user=None, viewer=None) -> list[dict]:
    """_build_row for many requests with the per-row lookups done in bulk: the
    days' AttendanceRecords (one query), the reviewer's delegations /
    escalations (once each) and the late days' shifts (one query). Each row
    is the same dict _build_row returns for that request on its own."""
    if not corrections:
        return []
    from apps.attendance.models import AttendanceRecord
    records = {
        (r.employee_id, r.date): r
        for r in AttendanceRecord.objects.filter(
            employee_id__in={c.employee_id for c in corrections},
            date__in={c.date for c in corrections},
        ).only('employee', *_RECORD_FIELDS)
    }
    acts = None
    if user:
        from apps.approvals.services import acts_for_checker
        acts = acts_for_checker(user, 'attendance')
    shifts = _late_shifts(corrections, records)
    return [
        _build_row(c, user, viewer, record=records.get((c.employee_id, c.date)), acts=acts,
                   shift=shifts.get(c.pk, _LOOKUP))
        for c in corrections
    ]


def _late_shifts(corrections: list, records: dict) -> dict:
    """{correction pk: effective shift} for the late requests whose late
    details need one (late_details: a record with a first Clock In)."""
    wanted = []
    for c in corrections:
        record = records.get((c.employee_id, c.date))
        if c.kind == AttendanceCorrection.KIND_LATE and record is not None and record.first_punch_in:
            wanted.append((c, record.date))
    if not wanted:
        return {}
    from core.cache_service import ShiftCacheService
    resolved = ShiftCacheService.get_effective_many([(c.employee, day) for c, day in wanted])
    return {c.pk: resolved[(c.employee_id, day)] for c, day in wanted}


def _build_row(c: AttendanceCorrection, user=None, viewer=None, *, record=_LOOKUP, acts=None,
               shift=_LOOKUP) -> dict:
    """One request. `user` = the reviewer (decides can_action, as before);
    `viewer` = whoever sees the row (decides whether the medical proof is
    offered; the employee's own list passes only viewer). A file URL is never
    included — proof is streamed by CorrectionDocumentView after the same check.
    record / acts / shift: preloaded by _build_rows (left out: looked up here)."""
    can_action = False
    if user and c.status == AttendanceCorrection.STATUS_PENDING:
        can_action = _can_approve_at_stage(user, c, 'l1', acts)
    elif user and c.status == AttendanceCorrection.STATUS_L2_PENDING:
        can_action = _can_approve_at_stage(user, c, 'l2', acts)

    employee = c.employee

    # Original (as-punched) times for that date, for context alongside what was requested.
    if record is _LOOKUP:
        from apps.attendance.models import AttendanceRecord
        record = AttendanceRecord.objects.filter(employee=employee, date=c.date).only(
            *_RECORD_FIELDS,
        ).first()
    original_in  = record.first_punch_in.strftime('%H:%M') if record and record.first_punch_in else None
    original_out = record.last_punch_out.strftime('%H:%M') if record and record.last_punch_out else None

    return {
        'id':                 str(c.pk),
        'employee_id':        employee.employee_id or '',
        'name':               employee.full_name or '',
        'department':         employee.department or '',
        'branch':             employee.branch or '',
        'date':               c.date.strftime('%Y-%m-%d'),
        'punch_type':         c.punch_type,
        'original_in':        original_in,
        'original_out':       original_out,
        'requested_in':       c.requested_in_time.strftime('%H:%M') if c.requested_in_time else None,
        'requested_out':      c.requested_out_time.strftime('%H:%M') if c.requested_out_time else None,
        'reason':             c.reason,
        'notes':              c.notes or '',
        'status':             c.status,
        'l1_approver_name':   c.l1_approver.full_name if c.l1_approver else None,
        'l1_status':          c.l1_status,
        'l1_remarks':         c.l1_remarks or '',
        'l2_approver_name':   c.l2_approver.full_name if c.l2_approver else None,
        'l2_status':          c.l2_status,
        'l2_remarks':         c.l2_remarks or '',
        'can_action':         can_action,
        'reviewed_by':        c.reviewed_by.full_name if c.reviewed_by else None,
        'reviewed_at':        c.reviewed_at.strftime('%Y-%m-%d %H:%M') if c.reviewed_at else None,
        'created_at':         c.created_at.strftime('%Y-%m-%d %H:%M'),
        **_late_fields(c, record, viewer or user, shift),
    }


def _late_fields(c: AttendanceCorrection, record, user, shift=_LOOKUP) -> dict:
    is_late = c.kind == AttendanceCorrection.KIND_LATE
    out = {
        'kind':             c.kind,
        'reason_label':     c.get_reason_display(),
        'status_label':     c.get_status_display(),
    }
    if not is_late:
        return out
    from apps.attendance import services_late_justification as late
    has_doc = bool(c.supporting_document)
    can_view = bool(user) and late.can_view_document(user, c)
    decision_remarks = c.l2_remarks if c.l2_status else c.l1_remarks
    asked = timezone.localtime(c.resubmission_requested_at).date() if c.resubmission_requested_at else None
    auto_closed = late.closed_automatically(c)
    awaiting = late.awaiting_explanation(c)
    if not c.reason:
        out['reason_label'] = 'Not provided'
    if auto_closed:
        out['status_label'] = 'Closed — no longer late'
        decision_remarks = late.AUTO_CLOSED_MESSAGE
    out.update({
        'auto_raised':          late.is_auto_raised(c),
        'awaiting_explanation': awaiting,
        'can_add_explanation':  bool(user) and user.id == c.employee_id and awaiting
                                and c.date <= timezone.localdate() <= late.deadline_for(c.date),
        'closed_automatically': auto_closed,
        'late_details':         (late.late_details(c.employee, record) if shift is _LOOKUP
                                 else late.late_details(c.employee, record, shift=shift)),
        'explanation':          c.notes or '',
        'has_document':         has_doc,
        'can_view_document':    can_view,
        'document_name':        c.document_name if can_view else '',
        'proof_required':       c.reason == AttendanceCorrection.REASON_MEDICAL,
        'missing_proof':        not has_doc,
        'rejection_reason':     decision_remarks if c.status in (AttendanceCorrection.STATUS_REJECTED,
                                                                 AttendanceCorrection.STATUS_RESUBMIT) else '',
        'resubmission_count':   c.resubmission_count,
        'resubmit_by':          late.deadline_for(asked).isoformat() if asked else None,
        'can_resubmit':         bool(user) and user.id == c.employee_id and c.status == AttendanceCorrection.STATUS_RESUBMIT
                                and asked is not None and timezone.localdate() <= late.deadline_for(asked),
        'late_excused':         bool(record and record.late_excused and c.status == AttendanceCorrection.STATUS_APPROVED),
        'attendance_status':    record.status_display if record else None,
    })
    return out
