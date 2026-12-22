"""
Late-arrival justification (AttendanceCorrection, kind=late_justification).

An employee explains a day marked late — Medical, Transport, Personal or
Other — within LATE_JUSTIFICATION_WINDOW_DAYS calendar days. Medical needs
proof (PDF / JPG / PNG, at most 5 MB, checked by content). It goes through
the same Manager (L1) → HR (L2) chain as punch corrections
(apps.attendance.services_hr_corrections). Reviewers approve, reject (reason
required) or ask for a resubmission (reason required); the employee then
resubmits the same request, optionally with replacement proof.

Full approval marks the AttendanceRecord late_excused: the punches and the
"late" status stay as they were, the day is shown "Late (Excused)", and
payroll does not count it as a late mark (apps.payroll.views.cycles).

Medical proof is visible only to the employee who uploaded it and to users
holding attendance.medical_proof_view (or settings.edit) who can reach the
request — never to a reviewer just because they are its manager.

Late clock-in requests are also raised automatically: an employee's own
Clock In that is late beyond the shift's grace period creates the same
request (created_by empty = raised by the system, no reason or explanation
yet) and notifies the approver at once — the employee does not have to do
anything. They may still add a reason / explanation / proof to it. Only one
request is ever raised per attendance day; a request whose day is no longer
late (punch time corrected, morning half-day leave approved, HR changed the
status) is closed automatically.
"""
from __future__ import annotations

import datetime
import io
import os

from django.db import transaction
from django.utils import timezone

from core.permissions import has_perm

from apps.attendance.models import AttendanceAuditLog, AttendanceCorrection, AttendanceRecord

LATE_JUSTIFICATION_WINDOW_DAYS = 3
PROOF_MAX_BYTES = 5 * 1024 * 1024
MEDICAL_PROOF_PERMISSION = 'attendance.medical_proof_view'
EXPLANATION_MAX = 1000          # the explanation itself is optional

# Days on which a late Clock In still carries a late mark; any other status
# (on leave, present after an HR edit, holiday, absent …) makes an open
# request obsolete.
LATE_MARK_STATUSES = (AttendanceRecord.STATUS_LATE, AttendanceRecord.STATUS_HALF_DAY,
                      AttendanceRecord.STATUS_INCOMPLETE)
AUTO_CLOSED_MESSAGE = 'Closed automatically — the day is no longer marked late.'
CLOSED = 'closed'      # list filter / calendar value for requests closed by the system (stored as rejected)

_PROOF_TYPES = {
    # extension → (format, content type)
    '.pdf':  ('PDF', 'application/pdf'),
    '.jpg':  ('JPEG', 'image/jpeg'),
    '.jpeg': ('JPEG', 'image/jpeg'),
    '.png':  ('PNG', 'image/png'),
}
CONTENT_TYPES = {fmt: ct for fmt, ct in _PROOF_TYPES.values()}


class LateJustificationError(Exception):
    """A caller-fixable problem; `field` names the request field when there is one."""

    def __init__(self, message: str, field: str = ''):
        super().__init__(message)
        self.field = field


# ── Proof validation ──────────────────────────────────────────────────────────

def detect_format(head: bytes) -> str | None:
    if head.startswith(b'%PDF-'):
        return 'PDF'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'PNG'
    if head.startswith(b'\xff\xd8\xff'):
        return 'JPEG'
    return None


def validate_proof(upload) -> None:
    """Size, extension and the file's actual content (not its name or declared type)."""
    if upload is None:
        return
    size = getattr(upload, 'size', None) or 0
    if size <= 0:
        raise LateJustificationError('The proof file is empty.', 'document')
    if size > PROOF_MAX_BYTES:
        raise LateJustificationError('The proof file must be 5 MB or smaller.', 'document')
    ext = os.path.splitext(getattr(upload, 'name', '') or '')[1].lower()
    if ext not in _PROOF_TYPES:
        raise LateJustificationError('Upload a PDF, JPG or PNG file.', 'document')
    upload.seek(0)
    data = upload.read()
    upload.seek(0)
    fmt = detect_format(data[:16])
    if fmt is None or fmt != _PROOF_TYPES[ext][0]:
        raise LateJustificationError('The file is not a valid PDF, JPG or PNG (its content does not match).',
                                     'document')
    if fmt == 'PDF':
        if b'%%EOF' not in data[-2048:]:
            raise LateJustificationError('The PDF file is incomplete or damaged.', 'document')
        return
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            if img.format != fmt:
                raise ValueError
            img.verify()
    except Exception:
        raise LateJustificationError('The image file is damaged or not a real JPG / PNG.', 'document') from None


# ── Eligibility ───────────────────────────────────────────────────────────────

def _today() -> datetime.date:
    return timezone.localdate()


def deadline_for(day: datetime.date) -> datetime.date:
    return day + datetime.timedelta(days=LATE_JUSTIFICATION_WINDOW_DAYS)


def late_record(employee, day: datetime.date) -> AttendanceRecord:
    record = AttendanceRecord.objects.filter(employee=employee, date=day).first()
    if record is None or not record.is_late:
        raise LateJustificationError('You can only explain a day on which you were marked late.', 'date')
    return record


def open_or_approved(employee, day: datetime.date):
    return (AttendanceCorrection.objects
            .filter(employee=employee, date=day, kind=AttendanceCorrection.KIND_LATE,
                    status__in=(*AttendanceCorrection.OPEN_STATUSES, AttendanceCorrection.STATUS_APPROVED))
            .order_by('-created_at').first())


def _check_window(day: datetime.date) -> None:
    today = _today()
    if day > today:
        raise LateJustificationError('The date cannot be in the future.', 'date')
    if today > deadline_for(day):
        raise LateJustificationError(
            f'Late arrivals can be explained within {LATE_JUSTIFICATION_WINDOW_DAYS} calendar days '
            f'(by {deadline_for(day):%d %b %Y}).', 'date')


def _reject_existing(existing) -> None:
    if existing.status == AttendanceCorrection.STATUS_APPROVED:
        raise LateJustificationError('This late arrival is already excused.', 'date')
    raise LateJustificationError('You already have an open justification for this date.', 'date')


def check_eligible(employee, day: datetime.date) -> AttendanceRecord:
    _check_window(day)
    record = late_record(employee, day)
    existing = open_or_approved(employee, day)
    if existing is not None:
        _reject_existing(existing)
    return record


def is_auto_raised(correction) -> bool:
    """Raised by the system on a late Clock In (not submitted by the employee)."""
    return correction.kind == AttendanceCorrection.KIND_LATE and correction.created_by_id is None


def awaiting_explanation(correction) -> bool:
    """An automatic request still open for review to which the employee has added
    nothing yet (no reason, explanation or proof)."""
    return (is_auto_raised(correction) and not correction.reason and not correction.notes
            and not correction.supporting_document
            and correction.status in (AttendanceCorrection.STATUS_PENDING, AttendanceCorrection.STATUS_L2_PENDING))


def closed_q():
    """Late requests closed by the system (status rejected, but no reviewer) — never a real rejection."""
    from django.db.models import Q
    return Q(kind=AttendanceCorrection.KIND_LATE, status=AttendanceCorrection.STATUS_REJECTED,
             reviewed_at__isnull=False, reviewed_by__isnull=True)


def closed_automatically(correction) -> bool:
    """Closed by the system because its day is no longer late — no reviewer acted on it."""
    return (correction.kind == AttendanceCorrection.KIND_LATE
            and correction.status == AttendanceCorrection.STATUS_REJECTED
            and correction.reviewed_at is not None and correction.reviewed_by_id is None)


def can_explain(employee, record: AttendanceRecord, open_dates: set) -> bool:
    """For the calendar / history: a late day still inside the window without an
    open or approved request (an automatic request awaiting an explanation does
    not count as one — callers leave those dates out of open_dates)."""
    return (record.is_late and not record.late_excused and record.date not in open_dates
            and record.date <= _today() <= deadline_for(record.date))


def blocking_dates(employee, dates_status: dict, year: int, month: int) -> set:
    """Dates of `dates_status` ({date: latest status}) the employee can no longer
    explain: an open or approved request, except automatic requests still awaiting
    an explanation (one query, only when there is an open request in the month)."""
    blocking = {d for d, st in dates_status.items() if st not in (AttendanceCorrection.STATUS_REJECTED, CLOSED)}
    if not blocking:
        return blocking
    from django.db.models import Q
    awaiting = set(
        AttendanceCorrection.objects.filter(
            employee=employee, kind=AttendanceCorrection.KIND_LATE, date__year=year, date__month=month,
            created_by__isnull=True, reason='', notes='',
            status__in=(AttendanceCorrection.STATUS_PENDING, AttendanceCorrection.STATUS_L2_PENDING),
        ).filter(Q(supporting_document='') | Q(supporting_document__isnull=True)).values_list('date', flat=True)
    )
    return blocking - awaiting


def _clean(reason: str, explanation: str) -> str:
    if reason and reason not in AttendanceCorrection.LATE_REASONS:       # optional
        raise LateJustificationError('Choose Medical, Transport, Personal or Other.', 'reason')
    explanation = (explanation or '').strip()          # optional
    if len(explanation) > EXPLANATION_MAX:
        raise LateJustificationError(f'Keep the explanation under {EXPLANATION_MAX} characters.', 'explanation')
    return explanation


# ── Routing ───────────────────────────────────────────────────────────────────

def route(employee) -> tuple:
    """(status, l1, l2) for a new request — the Approval Rules for attendance
    corrections (employee override, else the company rule): the L1 approver
    first, unless the employee manages a team or no L1 is configured, then L2.
    With neither configured, the request waits at the HR stage with no named
    approver — the Branch Admin of the employee's branch is notified and may
    act on it (apps.notifications.signals._late_hr_approvers)."""
    from apps.attendance.services_hr_corrections import _resolve_approval_chain
    l1, l2 = _resolve_approval_chain(employee)
    skip_l1 = bool(employee.role and employee.role.can_manage_team) or l1 is None
    status = AttendanceCorrection.STATUS_L2_PENDING if skip_l1 else AttendanceCorrection.STATUS_PENDING
    return status, None if skip_l1 else l1, l2


# ── Late duration ─────────────────────────────────────────────────────────────

def fmt_minutes(minutes: int) -> str:
    hours, mins = divmod(max(0, int(minutes)), 60)
    if not hours:
        return f'{mins} min'
    return f'{hours}h {mins:02d}m'


_UNSET = object()


def late_details(employee, record, shift=_UNSET) -> dict | None:
    """Shift, actual Clock In and how late it was — computed from the recorded
    first punch and the employee's effective shift for that day (nothing stored).
    `shift`: that effective shift when the caller already resolved it (lists)."""
    if record is None or not record.first_punch_in:
        return None
    if shift is _UNSET:
        from core.cache_service import ShiftCacheService
        shift = ShiftCacheService.get_effective(employee, record.date)
    if shift is None:
        return None
    start = datetime.datetime.combine(record.date, shift.start_time)
    actual = datetime.datetime.combine(record.date, record.first_punch_in)
    late_by = max(0, int((actual - start).total_seconds() // 60))
    grace = int(shift.grace_period_minutes or 0)
    return {
        'shift_start':          shift.start_time.strftime('%H:%M'),
        'shift_end':            shift.end_time.strftime('%H:%M'),
        'grace_minutes':        grace,
        'clock_in':             record.first_punch_in.strftime('%H:%M'),
        'late_by_minutes':      late_by,
        'beyond_grace_minutes': max(0, late_by - grace),
        'late_by_label':        fmt_minutes(late_by),
        'beyond_grace_label':   fmt_minutes(max(0, late_by - grace)),
    }


def still_late(record) -> bool:
    return bool(record is not None and record.is_late and record.status in LATE_MARK_STATUSES)


# ── Submit / resubmit ─────────────────────────────────────────────────────────

def _audit(correction, event, user, action, new_value='', remarks=''):
    from apps.attendance.services_audit_log import write_audit_log
    write_audit_log(employee=correction.employee, date=correction.date, event=event, performed_by=user,
                    record=correction.attendance_record, new_value=new_value[:200], action=action[:300],
                    remarks=remarks)


def _proof_note(upload) -> str:
    # The original file name can contain a patient's name — never logged.
    if upload is None:
        return 'no proof attached'
    ext = os.path.splitext(upload.name or '')[1].lower().lstrip('.').upper()
    return f'proof attached ({ext}, {max(1, round(upload.size / 1024))} KB)'


def _safe_name(upload) -> str:
    return os.path.basename(upload.name or 'proof')[:255]


def _lock_record(record) -> None:
    """Serialises everything that creates or fills the day's late request
    (the automatic raise on Clock In, the employee's own submission)."""
    list(AttendanceRecord.objects.select_for_update().filter(pk=record.pk).values_list('pk', flat=True))


def _explain(correction, employee, reason: str, explanation: str, document) -> AttendanceCorrection:
    """The employee adds a reason / explanation / proof to the automatic request.
    Its approvers and status stay as they are."""
    if not (reason or explanation or document is not None):
        raise LateJustificationError('Add a reason, an explanation or proof — or leave the request as it is; '
                                     'it can be reviewed without one.')
    correction.reason, correction.notes = reason, explanation
    if document is not None:
        correction.document_name = _safe_name(document)
        correction.supporting_document = document
    correction.save()
    _audit(correction, AttendanceAuditLog.EVENT_LATE_SUBMITTED, employee,
           f'Explanation added to the late clock-in request ({correction.get_reason_display() or "no reason"})',
           _proof_note(document))
    try:
        from apps.notifications.signals import notify_late_explanation_added
        notify_late_explanation_added(correction)
    except Exception:                                  # a notification never fails the request
        import logging
        logging.getLogger(__name__).exception('Late explanation notification failed for %s', correction.pk)
    return correction


def submit(*, employee, day: datetime.date, reason: str, explanation: str, document=None) -> AttendanceCorrection:
    explanation = _clean(reason, explanation)
    if reason == AttendanceCorrection.REASON_MEDICAL and document is None:
        raise LateJustificationError('Medical reasons need proof — upload a PDF, JPG or PNG.', 'document')
    validate_proof(document)
    with transaction.atomic():
        _check_window(day)
        record = late_record(employee, day)
        _lock_record(record)            # so two submissions (or a submission and the automatic raise) cannot both pass
        existing = open_or_approved(employee, day)
        if existing is not None:
            if awaiting_explanation(existing):
                return _explain(existing, employee, reason, explanation, document)
            _reject_existing(existing)
        status, l1, l2 = route(employee)
        correction = AttendanceCorrection(
            employee=employee, kind=AttendanceCorrection.KIND_LATE, date=day, punch_type='',
            reason=reason, notes=explanation, attendance_record=record, created_by=employee,
            status=status, l1_approver=l1, l2_approver=l2,
        )
        if document is not None:
            correction.document_name = _safe_name(document)
            correction.supporting_document = document
        correction.save()
        _audit(correction, AttendanceAuditLog.EVENT_LATE_SUBMITTED, employee,
               f'Late arrival justification submitted ({correction.get_reason_display() or "no reason"})', _proof_note(document))
    return correction


def resubmit(*, employee, correction_id, explanation: str, reason: str | None = None,
             document=None) -> AttendanceCorrection:
    with transaction.atomic():
        correction = (AttendanceCorrection.objects.select_for_update()
                      .filter(pk=correction_id, employee=employee, kind=AttendanceCorrection.KIND_LATE).first())
        if correction is None:
            raise LateJustificationError('Request not found.', 'not_found')
        if correction.status != AttendanceCorrection.STATUS_RESUBMIT:
            raise LateJustificationError('Only a request marked "Resubmission Required" can be resubmitted.')
        asked = timezone.localtime(correction.resubmission_requested_at).date() \
            if correction.resubmission_requested_at else correction.date
        if _today() > deadline_for(asked):
            raise LateJustificationError(
                f'Resubmit within {LATE_JUSTIFICATION_WINDOW_DAYS} calendar days of the request '
                f'(by {deadline_for(asked):%d %b %Y}).')
        reason = reason or correction.reason
        explanation = _clean(reason, explanation)
        validate_proof(document)
        if reason == AttendanceCorrection.REASON_MEDICAL and document is None and not correction.supporting_document:
            raise LateJustificationError('Medical reasons need proof — upload a PDF, JPG or PNG.', 'document')

        status, l1, l2 = route(employee)
        correction.reason, correction.notes = reason, explanation
        if document is not None:
            correction.document_name = _safe_name(document)
            correction.supporting_document = document       # the previous file stays in storage
        correction.status = status
        correction.l1_approver = l1
        correction.l2_approver = l2
        # The previous decision and its reason stay in the audit log.
        correction.l1_status = correction.l2_status = None
        correction.l1_remarks = correction.l2_remarks = ''
        correction.l1_actioned_at = correction.l2_actioned_at = None
        correction.reviewed_by, correction.reviewed_at = None, None
        correction.resubmission_count += 1
        correction.resubmission_requested_at = None
        correction.save()
        _audit(correction, AttendanceAuditLog.EVENT_LATE_RESUBMITTED, employee,
               f'Late arrival justification resubmitted (#{correction.resubmission_count}, '
               f'{correction.get_reason_display() or "no reason"})',
               _proof_note(document) if document is not None else 'previous proof kept'
               if correction.supporting_document else 'no proof attached')
    return correction


# ── Automatic request on a late Clock In ──────────────────────────────────────

def raise_for_late_clock_in(employee, record) -> AttendanceCorrection | None:
    """Called after the employee's own Clock In is processed. Creates the day's
    late clock-in request when the day is late beyond the grace period and no
    request exists for it yet (whatever its status — at most one per day, so
    no repeated requests or notifications). Not raised for a payroll-locked date.
    The post_save signal notifies the approver and the employee."""
    if not still_late(record) or record.late_excused:
        return None
    from apps.attendance.services_payroll_lock import locking_cycle
    if locking_cycle(employee, record.date):
        return None
    with transaction.atomic():
        _lock_record(record)
        if AttendanceCorrection.objects.filter(employee=employee, date=record.date,
                                               kind=AttendanceCorrection.KIND_LATE).exists():
            return None
        status, l1, l2 = route(employee)
        correction = AttendanceCorrection.objects.create(
            employee=employee, kind=AttendanceCorrection.KIND_LATE, date=record.date, punch_type='',
            reason='', notes='', attendance_record=record, created_by=None,
            status=status, l1_approver=l1, l2_approver=l2,
        )
        details = late_details(employee, record)
        summary = (f'clock-in {details["clock_in"]}, {details["late_by_label"]} late, '
                   f'{details["beyond_grace_label"]} beyond grace') if details else 'late clock-in'
        _audit(correction, AttendanceAuditLog.EVENT_LATE_SUBMITTED, None,
               f'Late clock-in approval request raised automatically ({summary})')
    return correction


def close_obsolete(employee, day: datetime.date, record=None) -> int:
    """Close the day's open late requests when the day is no longer late — a
    corrected punch time, an approved morning half-day leave, or an HR status
    change. Recorded as closed by the system (no reviewer); the employee is
    told why. Nothing else changes."""
    open_qs = AttendanceCorrection.objects.filter(
        employee=employee, date=day, kind=AttendanceCorrection.KIND_LATE,
        status__in=AttendanceCorrection.OPEN_STATUSES)
    if not open_qs.exists():
        return 0
    if record is None:
        record = AttendanceRecord.objects.filter(employee=employee, date=day).first()
    if still_late(record):
        return 0
    closed = 0
    now = timezone.now()
    with transaction.atomic():
        for correction in open_qs.select_for_update():
            correction.status = AttendanceCorrection.STATUS_REJECTED
            correction.reviewed_by, correction.reviewed_at = None, now
            correction.save()
            # A system event, not a rejection: nobody reviewed it.
            _audit(correction, AttendanceAuditLog.EVENT_RECALCULATED, None,
                   'Late clock-in request closed automatically (not rejected) — the day is no longer marked late',
                   remarks=AUTO_CLOSED_MESSAGE)
            closed += 1
    return closed


# ── Review side effects (called from services_hr_corrections) ────────────────

def mark_excused(correction, actioning_user) -> None:
    """Final approval: excuse the late day. Punches and status are not touched."""
    record = (AttendanceRecord.objects.select_for_update()
              .filter(pk=correction.attendance_record_id).first()
              or AttendanceRecord.objects.select_for_update()
              .filter(employee=correction.employee, date=correction.date).first())
    if record is None:
        return
    AttendanceRecord.objects.filter(pk=record.pk).update(late_excused=True, updated_at=timezone.now())
    correction.attendance_record = record
    _audit(correction, AttendanceAuditLog.EVENT_LATE_EXCUSED, actioning_user,
           'Late arrival excused — excluded from late-mark deductions',
           f'punch-in {record.first_punch_in:%H:%M} kept' if record.first_punch_in else '')


def audit_review(correction, actioning_user, *, stage: str, decision: str, remarks: str) -> None:
    who = 'Manager' if stage == 'l1' else 'HR'
    event, verb = {
        'approve': (AttendanceAuditLog.EVENT_LATE_APPROVED, 'approved'),
        'reject': (AttendanceAuditLog.EVENT_LATE_REJECTED, 'rejected'),
        'resubmit': (AttendanceAuditLog.EVENT_LATE_RESUBMIT_ASKED, 'sent back for resubmission'),
    }[decision]
    _audit(correction, event, actioning_user, f'Late arrival justification {verb} by {who}', remarks=remarks)


# ── Medical proof access ──────────────────────────────────────────────────────

def can_view_document(user, correction) -> bool:
    """The uploader, or a user explicitly granted medical-proof access who can
    reach this request (branch / assignment rules of the review queue)."""
    if user is None or not correction.supporting_document:
        return False
    if correction.employee_id == user.id:
        return True
    if not has_perm(user, MEDICAL_PROOF_PERMISSION):
        return False
    if has_perm(user, 'settings.edit'):
        return True
    from apps.attendance.services_hr_corrections import _is_branch_admin, _branch_admin_covers, _user_branch
    if _is_branch_admin(user):
        return _branch_admin_covers(user, correction.employee)
    branch = _user_branch(user)
    return not branch or (correction.employee.branch or '').strip() == branch


def read_document(correction) -> tuple[bytes, str]:
    field = correction.supporting_document
    reader = getattr(field.storage, 'read_via_download_api', None)
    if reader:
        content = reader(field.name)
    else:
        with field.open('rb') as fh:
            content = fh.read()
    fmt = detect_format(content[:16])
    if fmt is None:
        raise ValueError('unrecognised stored proof')
    return content, CONTENT_TYPES[fmt]
