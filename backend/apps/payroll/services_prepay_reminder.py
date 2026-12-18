"""
Pre-payroll reminder (Payroll Settings → Pre-Payroll Reminder; off by default).

Before payroll is processed, tells
* employees about their own discrepancies in the payroll period — working days with
  no attendance, missing punches (incomplete records), requests sent back to them,
  and their own requests still awaiting approval — with the dates;
* approvers about the leave, WFH and attendance requests of the period waiting for
  their action (the request's current approver, as in approval escalations, plus
  active delegates).

A person who is both gets one message with both parts. Discrepancies come from the
payroll attendance check (views.cycles.attendance_gaps): payroll employees only,
approved leave, holidays, weekly offs, days outside employment and today / future
dates are already skipped; open records of shifts that have not ended yet
(overnight shifts that started yesterday) are skipped here.

Sent automatically N days before the period ends, at the configured time
(tasks.send_prepayroll_reminders), or from the payroll run (Send Payroll Reminder).
At most one reminder per person per payroll period per day: each send is recorded
in the existing AuditLog (module 'payroll', object_id prepay:<period end>:<day>)
with its recipients, and anyone already listed that day is skipped.
"""
from __future__ import annotations

import datetime
import logging
import zlib
from collections import defaultdict

from django.db import connection, transaction
from django.utils import timezone
from django.utils.html import escape

logger = logging.getLogger(__name__)

ACTION_SENT = 'payroll_prepay_reminder_sent'
TEMPLATE = 'payroll_prepayroll_reminder'
PENDING = ('pending', 'l2_pending')


def reference(period_end: datetime.date, day: datetime.date) -> str:
    return f'prepay:{period_end.isoformat()}:{day.isoformat()}'


def _fmt(d) -> str:
    if isinstance(d, str):
        d = datetime.date.fromisoformat(d)
    return d.strftime('%d %b %Y')


def _span(start, end) -> str:
    return _fmt(start) if start == end else f'{_fmt(start)} – {_fmt(end)}'


# ── Which period / cycles ────────────────────────────────────────────────────

def due_period(settings_obj, now=None):
    """(start, end, pay_date) of the period whose reminder is due now, else None:
    reminder on, the period ends `days_before` days from today, and the reminder
    time has passed."""
    from apps.payroll.tasks import payroll_period
    if not settings_obj or not settings_obj.prepay_reminder_enabled:
        return None
    now = timezone.localtime(now or timezone.now())
    if now.time() < settings_obj.prepay_reminder_time:
        return None
    target = now.date() + datetime.timedelta(days=settings_obj.prepay_reminder_days_before)
    start, end, pay = payroll_period(settings_obj, target.year, target.month)
    return (start, end, pay) if end == target else None


def period_cycles(start, end, pay):
    """The period's payroll cycles: existing (not cancelled) cycles ending on `end`;
    branches with payroll employees and no cycle yet get an unsaved cycle for the
    period (never saved — used only to find the employees)."""
    from apps.payroll.models import PayrollCycle
    from apps.payroll.tasks import _payroll_branches
    existing = list(PayrollCycle.objects.filter(cycle_end=end).exclude(status=PayrollCycle.STATUS_CANCELLED)
                    .select_related('branch'))
    company_wide = [c for c in existing if c.branch_id is None]
    if company_wide:
        return company_wide[:1]
    covered = {c.branch_id for c in existing}
    return existing + [PayrollCycle(branch=b, cycle_start=start, cycle_end=end, pay_date=pay)
                       for b in _payroll_branches(end) if b.id not in covered]


# ── What each person is told ─────────────────────────────────────────────────

def _ongoing_open_records(employee_ids, day, now) -> set:
    """Employees whose open record on `day` belongs to a shift that has not ended yet
    (an overnight shift: end + missing-punch grace is still ahead)."""
    from apps.attendance.services_unpunch import _DEFAULT_GRACE_MINUTES, _get_settings
    from core.cache_service import ShiftCacheService
    if not employee_ids:
        return set()
    cfg = _get_settings()
    grace = getattr(getattr(cfg, 'working_hours', None), 'missing_punch_grace_minutes', _DEFAULT_GRACE_MINUTES)
    out = set()
    for eid, shift in ShiftCacheService.get_effective_map(list(employee_ids), day).items():
        if shift.end_time and shift.start_time and shift.end_time <= shift.start_time:
            ends = timezone.make_aware(datetime.datetime.combine(day + datetime.timedelta(days=1), shift.end_time))
            if now < ends + datetime.timedelta(minutes=grace or 0):
                out.add(eid)
    return out


def _approvers(req, kind) -> list:
    """Current approver(s) of a pending request (+ active delegates for leave /
    attendance), as approval escalations resolve them."""
    from apps.approvals.escalation import _current_approvers, _stage
    from apps.approvals.services import with_delegates
    stage = _stage(req)
    if kind == 'wfh':
        approver = req.l1_approver if stage == 'l1' else req.l2_approver
        if approver:
            return [approver]
        if stage == 'l1':
            return []
        from apps.notifications.recipients import fallback_hr_approvers
        return fallback_hr_approvers(req.employee, 'wfh.approve')
    return with_delegates(_current_approvers(req, stage, kind), kind)


def collect(cycles, now=None) -> dict:
    """{user_id: {'user', 'missing', 'incomplete', 'own', 'approve'}} for the cycles."""
    from apps.attendance.models import AttendanceCorrection
    from apps.hrms.models import LeaveRequest, WorkFromHomeRequest
    from apps.payroll.services_attendance_gate import cycle_gaps, payroll_population
    now = timezone.localtime(now or timezone.now())
    people: dict = {}

    def person(user):
        return people.setdefault(user.pk, {'user': user, 'missing': [], 'incomplete': [], 'own': [], 'approve': []})

    for cycle in cycles:
        employees = payroll_population(cycle)
        if not employees:
            continue
        by_id = {e.id: e for e in employees}
        ids = list(by_id)
        # Requests whose employee is in the payroll population of this cycle.
        start, end = cycle.cycle_start, cycle.cycle_end

        leaves = list(LeaveRequest.objects.filter(employee_id__in=ids, status__in=PENDING,
                                                  start_date__lte=end, end_date__gte=start)
                      .select_related('employee', 'l1_approver', 'l2_approver').order_by('start_date'))
        wfh = list(WorkFromHomeRequest.objects.filter(employee_id__in=ids, status__in=PENDING,
                                                      start_date__lte=end, end_date__gte=start)
                   .select_related('employee', 'l1_approver', 'l2_approver').order_by('start_date'))
        corrections = list(AttendanceCorrection.objects.filter(
            employee_id__in=ids, date__range=(start, end),
            status__in=(*PENDING, AttendanceCorrection.STATUS_RESUBMIT),
        ).select_related('employee', 'l1_approver', 'l2_approver').order_by('date'))

        # Days covered by a request awaiting approval are reported as that request, not as missing.
        requested = defaultdict(set)
        for r in leaves + wfh:
            d = max(r.start_date, start)
            while d <= min(r.end_date, end):
                requested[r.employee_id].add(d.isoformat())
                d += datetime.timedelta(days=1)
        for r in corrections:
            requested[r.employee_id].add(r.date.isoformat())

        gaps = cycle_gaps(cycle, employees)
        by_uuid = {str(i): e for i, e in by_id.items()}
        yesterday_date = now.date() - datetime.timedelta(days=1)
        yesterday = yesterday_date.isoformat()
        ongoing = _ongoing_open_records(
            [by_uuid[g['employee_uuid']].id for g in gaps
             if yesterday in g['incomplete_dates'] and g['employee_uuid'] in by_uuid],
            yesterday_date, now)
        for g in gaps:
            emp = by_uuid.get(g['employee_uuid'])
            if emp is None:
                continue
            missing = [d for d in g['missing_dates'] if d not in requested[emp.id]]
            incomplete = [d for d in g['incomplete_dates'] if d not in requested[emp.id]
                          and not (d == yesterday and emp.id in ongoing)]
            if missing or incomplete:
                p = person(emp)
                p['missing'] += missing
                p['incomplete'] += incomplete

        for kind, rows in (('leave', leaves), ('wfh', wfh)):
            for r in rows:
                what = (f'Leave request ({r.get_leave_type_display()}), ' if kind == 'leave'
                        else 'Work from home request, ') + _span(r.start_date, r.end_date)
                person(r.employee)['own'].append(f'{what} — awaiting approval')
                for a in _approvers(r, kind):
                    if a and a.is_active and a.pk != r.employee_id:
                        person(a)['approve'].append(f'{r.employee.full_name or r.employee.email}: {what}')
        for r in corrections:
            what = ('Late arrival justification' if getattr(r, 'kind', '') == 'late_justification'
                    else 'Attendance correction') + f', {_fmt(r.date)}'
            if r.status == AttendanceCorrection.STATUS_RESUBMIT:
                person(r.employee)['own'].append(f'{what} — sent back to you; please update and resubmit')
                continue
            person(r.employee)['own'].append(f'{what} — awaiting approval')
            for a in _approvers(r, 'attendance'):
                if a and a.is_active and a.pk != r.employee_id:
                    person(a)['approve'].append(f'{r.employee.full_name or r.employee.email}: {what}')
    for p in people.values():
        p['missing'] = sorted(set(p['missing']))
        p['incomplete'] = sorted(set(p['incomplete']))
    return {k: v for k, v in people.items()
            if v['user'].is_active and (v['missing'] or v['incomplete'] or v['own'] or v['approve'])}


def _details_html(p) -> str:
    def block(title, items):
        if not items:
            return ''
        return (f'<p style="margin:14px 0 4px"><strong>{escape(title)}</strong></p><ul style="margin:0">'
                + ''.join(f'<li>{escape(i)}</li>' for i in items) + '</ul>')
    return (block('Working days with no attendance', [_fmt(d) for d in p['missing']])
            + block('Missing punch (punch-in or punch-out not recorded)', [_fmt(d) for d in p['incomplete']])
            + block('Your requests', p['own'])
            + block('Requests waiting for your approval', p['approve']))


def _summary(p) -> str:
    parts = []
    if p['missing']:
        parts.append(f'{len(p["missing"])} day(s) with no attendance')
    if p['incomplete']:
        parts.append(f'{len(p["incomplete"])} missing punch(es)')
    if p['own']:
        parts.append(f'{len(p["own"])} of your request(s) open')
    if p['approve']:
        parts.append(f'{len(p["approve"])} request(s) waiting for your approval')
    return ', '.join(parts)


# ── Send ─────────────────────────────────────────────────────────────────────

def send(cycles, period_start, period_end, *, source: str, actor=None, now=None) -> dict:
    """Remind everyone with something to act on in the period, skipping anyone already
    reminded for this period today. Returns counts."""
    from apps.accounts.models import AuditLog
    from apps.payroll.notifications import _notify, _send_email
    now = timezone.localtime(now or timezone.now())
    ref = reference(period_end, now.date())
    with transaction.atomic():
        # One sender at a time per period and day (scheduled job and the button).
        with connection.cursor() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(%s)', [zlib.crc32(ref.encode())])
        already = set()
        for changes in AuditLog.objects.filter(module='payroll', action=ACTION_SENT, object_id=ref) \
                .values_list('changes', flat=True):
            already.update((changes or {}).get('recipients', []))
        people = collect(cycles, now)
        due = {uid: p for uid, p in people.items() if str(uid) not in already}
        result = {
            'employees': sum(1 for p in due.values() if p['missing'] or p['incomplete'] or p['own']),
            'approvers': sum(1 for p in due.values() if p['approve']),
            'recipients': len(due),
            'already_reminded': len(people) - len(due),
        }
        if due:
            AuditLog.objects.create(
                user=actor, module='payroll', action=ACTION_SENT, object_id=ref,
                changes={'source': source, 'period_start': period_start.isoformat(),
                         'period_end': period_end.isoformat(), 'recipients': [str(u) for u in due],
                         'employees': result['employees'], 'approvers': result['approvers']},
            )
        period = _span(period_start, period_end)

        def deliver():
            for p in due.values():
                user = p['user']
                summary = _summary(p)
                _notify(user, 'Payroll reminder: action needed before payroll',
                        f'Payroll period {period}: {summary}. Please complete these before payroll is processed.',
                        ref)
                _send_email(user, TEMPLATE, {
                    'name': user.full_name or user.email,
                    'period': period,
                    'summary': summary,
                    'details': _details_html(p),
                })
        transaction.on_commit(deliver)
    logger.info('Pre-payroll reminder %s (%s): %s', ref, source, result)
    return result


def current_period(settings_obj, today):
    """(start, end, pay) of the payroll period running today (or the next one, when
    today's month period has already ended)."""
    from apps.payroll.tasks import payroll_period
    start, end, pay = payroll_period(settings_obj, today.year, today.month)
    if end < today:
        y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        start, end, pay = payroll_period(settings_obj, y, m)
    return start, end, pay


def send_test(user, now=None) -> dict:
    """Test email to `user` only (Payroll Settings → Send test email to me): the reminder
    email with the current period's counts and one example of what a person receives,
    for the branches the user has payroll access to. Sent synchronously so delivery
    problems (e.g. SMTP) are reported; not recorded as a reminder (the daily limit and
    everyone else are unaffected). Raises on a send failure."""
    from apps.accounts.utils import send_template_email
    from apps.payroll.models import PayrollSettings
    from apps.payroll.notifications import _company_name
    from apps.payroll.services_payroll_approval import cycle_in_scope
    now = timezone.localtime(now or timezone.now())
    start, end, pay = current_period(PayrollSettings.objects.first(), now.date())
    cycles = [c for c in period_cycles(start, end, pay) if cycle_in_scope(user, c)]
    people = list(collect(cycles, now).values())
    counts = {
        'employees': sum(1 for p in people if p['missing'] or p['incomplete'] or p['own']),
        'approvers': sum(1 for p in people if p['approve']),
        'missing_days': sum(len(p['missing']) for p in people),
        'missing_punches': sum(len(p['incomplete']) for p in people),
        'pending_requests': sum(len(p['approve']) for p in people),
    }
    sample = max(people, key=lambda p: len(p['missing']) + len(p['incomplete']) + len(p['own']) + len(p['approve']),
                 default=None)
    period = _span(start, end)
    details = (
        '<p style="padding:8px 12px;background:#fff7e6;border-radius:6px"><strong>Test email</strong> — sent only to '
        'you. No employee or approver has been emailed.</p>'
        f'<p>If the reminder were sent now for <strong>{escape(period)}</strong> (data up to yesterday):</p><ul>'
        f'<li>{counts["employees"]} employee(s) to remind — {counts["missing_days"]} day(s) without attendance, '
        f'{counts["missing_punches"]} missing punch(es)</li>'
        f'<li>{counts["approvers"]} approver(s) with {counts["pending_requests"]} pending request(s)</li></ul>'
        + (('<p style="margin-top:14px"><strong>Example — what one person would receive:</strong></p>'
            + _details_html(sample)) if sample else '<p>No one has anything to complete right now.</p>'))
    send_template_email(user.email, TEMPLATE, {
        'name': user.full_name or user.email, 'period': f'{period} (test)',
        'summary': 'this is a test of the pre-payroll reminder', 'details': details,
        'company_name': _company_name(),
    })
    return {**counts, 'period_start': start.isoformat(), 'period_end': end.isoformat(), 'sent_to': user.email}


def run_scheduled(now=None) -> dict:
    """For the current company: send the reminder when it is due."""
    from apps.payroll.models import PayrollSettings
    period = due_period(PayrollSettings.objects.first(), now)
    if period is None:
        return {'skipped': True}
    start, end, pay = period
    return send(period_cycles(start, end, pay), start, end, source='scheduled', now=now)
